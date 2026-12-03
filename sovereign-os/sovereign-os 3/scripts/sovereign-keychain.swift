// SUPERSEDED, unactivated historical experiment. Use sovereign-keychain.c for further review.
// Preserved original source: commit 9497c1f. This file is not built or invoked by the launcher.
// PROPOSED local-development custody prototype. Never run against Keychain before explicit approval.
// ADR-0014. Compile-only production validation; SOVEREIGN_PROTOCOL_TESTING never calls Security APIs.
import Foundation
import Security
import Darwin

let protocolHeader = "SOVEREIGN-KEYCHAIN/1"
let allowedProviders: Set<String> = ["openai", "anthropic", "kimi"]
let service = "org.sovereign-os.development.api-credentials.v1"
let maximumFrame = 8192

enum CustodyFailure: String, Error {
    case invalidRequest = "invalid_request"
    case unavailable, denied, cancelled, missing, exists
    case unsafeACL = "unsafe_acl"
    case storageUncertain = "storage_uncertain"
    case invalidSecret = "invalid_secret"
}

func secretIsValid(_ value: String) -> Bool {
    let bytes = Array(value.utf8)
    return !bytes.isEmpty && bytes.count <= 4096 && bytes.allSatisfy { $0 >= 33 && $0 <= 126 }
}

struct Request {
    let operation: String
    let provider: String
    let secret: String?

    init(_ bytes: Data) throws {
        guard bytes.count <= maximumFrame, let text = String(data: bytes, encoding: .utf8) else {
            throw CustodyFailure.invalidRequest
        }
        let fields = text.components(separatedBy: "\n")
        guard fields.count >= 4, fields[0] == protocolHeader, allowedProviders.contains(fields[2]),
              fields.last == "", ["LOAD", "STORE"].contains(fields[1]) else {
            throw CustodyFailure.invalidRequest
        }
        if fields[1] == "LOAD" {
            guard fields.count == 4 else { throw CustodyFailure.invalidRequest }
            secret = nil
        } else {
            guard fields.count == 5, secretIsValid(fields[3]) else { throw CustodyFailure.invalidRequest }
            secret = fields[3]
        }
        operation = fields[1]
        provider = fields[2]
    }
}

func pipeDescriptor(_ descriptor: Int32) -> Bool {
    var info = stat()
    return fstat(descriptor, &info) == 0 && (info.st_mode & S_IFMT) == S_IFIFO
}

func readRequest() throws -> Request {
    var bytes = Data()
    var block = [UInt8](repeating: 0, count: 1024)
    while bytes.count <= maximumFrame {
        let count = block.withUnsafeMutableBytes { Darwin.read(STDIN_FILENO, $0.baseAddress, $0.count) }
        if count < 0 { throw CustodyFailure.invalidRequest }
        if count == 0 { return try Request(bytes) }
        bytes.append(contentsOf: block.prefix(count))
    }
    throw CustodyFailure.invalidRequest
}

#if SOVEREIGN_PROTOCOL_TESTING
// Compile-time-only fake. There is no runtime switch from the production binary to a fake backend.
func execute(_ request: Request) throws -> String? {
    if request.provider == "anthropic" { throw CustodyFailure.denied }
    if request.provider == "kimi" { throw CustodyFailure.unsafeACL }
    return request.operation == "LOAD" ? "synthetic-protocol-key" : nil
}
#else
func checkStatus(_ status: OSStatus) throws {
    switch status {
    case errSecSuccess: return
    case errSecItemNotFound: throw CustodyFailure.missing
    case errSecDuplicateItem: throw CustodyFailure.exists
    case errSecUserCanceled: throw CustodyFailure.cancelled
    case errSecAuthFailed: throw CustodyFailure.denied
    default: throw CustodyFailure.unavailable // Never print API errors, paths, item attributes or data.
    }
}

func loginKeychain() throws -> SecKeychain {
    // Fixed login file for this OS account, not HOME, a caller path or the mutable search/default list.
    guard getuid() != 0, let entry = getpwuid(getuid()), let home = entry.pointee.pw_dir else {
        throw CustodyFailure.unavailable
    }
    let path = String(cString: home) + "/Library/Keychains/login.keychain-db"
    var info = stat()
    guard lstat(path, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
          info.st_uid == getuid(), info.st_nlink == 1 else { throw CustodyFailure.unavailable }
    var keychain: SecKeychain?
    try checkStatus(SecKeychainOpen(path, &keychain))
    guard let keychain else { throw CustodyFailure.unavailable }
    return keychain
}

func aclEntries(_ access: SecAccess) throws -> [SecACL] {
    var list: CFArray?
    try checkStatus(SecAccessCopyACLList(access, &list))
    guard let entries = list as? [SecACL], !entries.isEmpty, entries.count <= 16 else {
        throw CustodyFailure.unsafeACL
    }
    return entries
}

func verifyAccess(_ access: SecAccess) throws {
    var decrypt = false
    var owner = false
    for acl in try aclEntries(access) {
        var apps: CFArray?
        var description: CFString?
        var prompt = SecKeychainPromptSelector(rawValue: 0)
        try checkStatus(SecACLCopyContents(acl, &apps, &description, &prompt))
        // nil means every app is trusted; even one trusted helper/shell/Python entry is forbidden.
        guard let apps, CFArrayGetCount(apps) == 0,
              prompt.rawValue & SecKeychainPromptSelector.requirePassphase.rawValue != 0 else {
            throw CustodyFailure.unsafeACL
        }
        let authorizations = SecACLCopyAuthorizations(acl) as NSArray
        decrypt = decrypt || authorizations.contains(kSecACLAuthorizationDecrypt)
        owner = owner || authorizations.contains(kSecACLAuthorizationChangeACL)
    }
    guard decrypt && owner else { throw CustodyFailure.unsafeACL }
}

func accessFor(_ provider: String) throws -> SecAccess {
    let descriptor = "Sovereign Development: \(provider) API credential" as CFString
    var access: SecAccess?
    try checkStatus(SecAccessCreate(descriptor, [] as CFArray, &access))
    guard let access else { throw CustodyFailure.unavailable }
    // SecAccessCreate's default safe entry trusts all apps. Empty EVERY entry before adding anything.
    for acl in try aclEntries(access) {
        try checkStatus(SecACLSetContents(acl, [] as CFArray, descriptor, .requirePassphase))
    }
    try verifyAccess(access)
    return access
}

func verifyItem(_ item: SecKeychainItem) throws {
    var access: SecAccess?
    try checkStatus(SecKeychainItemCopyAccess(item, &access))
    guard let access else { throw CustodyFailure.unsafeACL }
    try verifyAccess(access)
}

func itemReference(_ raw: CFTypeRef?) throws -> SecKeychainItem {
    guard let raw, CFGetTypeID(raw) == SecKeychainItemGetTypeID() else { throw CustodyFailure.unavailable }
    return unsafeBitCast(raw, to: SecKeychainItem.self)
}

func execute(_ request: Request) throws -> String? {
    let keychain = try loginKeychain()
    let identity: [CFString: Any] = [kSecClass: kSecClassGenericPassword, kSecAttrService: service,
                                    kSecAttrAccount: request.provider]
    if request.operation == "STORE" {
        let access = try accessFor(request.provider)
        var add = identity
        add[kSecUseKeychain] = keychain
        add[kSecAttrAccess] = access
        add[kSecValueData] = Data(request.secret!.utf8)
        add[kSecReturnRef] = true
        var raw: CFTypeRef?
        try checkStatus(SecItemAdd(add as CFDictionary, &raw)) // Create-only; duplicate never updates.
        do { try verifyItem(itemReference(raw)) }
        catch { throw CustodyFailure.storageUncertain } // An item may exist. Never silently delete/rewrite it.
        return nil
    }
    var query = identity
    query[kSecMatchSearchList] = [keychain] as CFArray
    query[kSecMatchLimit] = kSecMatchLimitOne
    query[kSecReturnRef] = true
    var raw: CFTypeRef?
    try checkStatus(SecItemCopyMatching(query as CFDictionary, &raw)) // Metadata/reference only, no data.
    let item = try itemReference(raw)
    try verifyItem(item)
    var data: CFTypeRef?
    let exact: [CFString: Any] = [kSecClass: kSecClassGenericPassword, kSecMatchItemList: [item] as CFArray,
                                kSecMatchLimit: kSecMatchLimitOne, kSecReturnData: true]
    try checkStatus(SecItemCopyMatching(exact as CFDictionary, &data))
    // Always Allow may change the ACL during a prompt. Do not return the credential if that happened.
    try verifyItem(item)
    guard let bytes = data as? Data, let secret = String(data: bytes, encoding: .utf8), secretIsValid(secret) else {
        throw CustodyFailure.invalidSecret
    }
    return secret
}
#endif

// No terminal/file transport and no command arguments. Launcher's anonymous pipes are the only supported caller.
guard CommandLine.arguments.count == 1, pipeDescriptor(STDIN_FILENO), pipeDescriptor(STDOUT_FILENO) else {
    exit(64) // In particular, never write a secret or diagnostics to a terminal or redirected regular file.
}
alarm(50) // Process-local watchdog; the custody client has its own earlier deadline and reaps on cancellation.
var coreLimit = rlimit(rlim_cur: 0, rlim_max: 0)
_ = setrlimit(RLIMIT_CORE, &coreLimit)
let response: String
let exitCode: Int32
do {
    let request = try readRequest()
    if let secret = try execute(request) { response = protocolHeader + "\nOK\n" + secret + "\n" }
    else { response = protocolHeader + "\nSTORED\n" }
    exitCode = 0
} catch let error as CustodyFailure {
    response = protocolHeader + "\nERROR\n" + error.rawValue + "\n"
    exitCode = 1
} catch {
    response = protocolHeader + "\nERROR\nunavailable\n"
    exitCode = 1
}
FileHandle.standardOutput.write(Data(response.utf8))
exit(exitCode)
