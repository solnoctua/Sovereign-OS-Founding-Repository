/* Proposed, unactivated local-development custody experiment: ADR-0014.
 * Production binaries must not be executed before explicit device-test approval.
 * SOVEREIGN_PROTOCOL_TESTING excludes every Security API operation at compile time.
 */
#include <CoreFoundation/CoreFoundation.h>
#include <Security/Security.h>
#include <errno.h>
#include <limits.h>
#include <pwd.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <unistd.h>

#define HEADER "SOVEREIGN-KEYCHAIN/1\n"
#define MAX_FRAME 8192
#define MAX_SECRET 4096

typedef enum {
    OK, INVALID_REQUEST, UNAVAILABLE, DENIED, CANCELLED, MISSING, EXISTS,
    UNSAFE_ACL, STORAGE_UNCERTAIN, INVALID_SECRET
} Result;
typedef struct {
    bool store;
    unsigned provider;
    uint8_t secret[MAX_SECRET];
    size_t secret_length;
} Request;

static const char *error_code(Result result) {
    switch (result) {
        case INVALID_REQUEST: return "invalid_request";
        case DENIED: return "denied";
        case CANCELLED: return "cancelled";
        case MISSING: return "missing";
        case EXISTS: return "exists";
        case UNSAFE_ACL: return "unsafe_acl";
        case STORAGE_UNCERTAIN: return "storage_uncertain";
        case INVALID_SECRET: return "invalid_secret";
        default: return "unavailable";
    }
}

static bool valid_secret(const uint8_t *bytes, size_t length) {
    if (length == 0 || length > MAX_SECRET) return false;
    for (size_t i = 0; i < length; ++i) if (bytes[i] < 33 || bytes[i] > 126) return false;
    return true;
}

static bool pipe_descriptor(int descriptor) {
    struct stat info;
    return fstat(descriptor, &info) == 0 && S_ISFIFO(info.st_mode);
}

static bool equal_field(const uint8_t *field, size_t length, const char *expected) {
    return strlen(expected) == length && memcmp(field, expected, length) == 0;
}

static Result parse_request(const uint8_t *bytes, size_t length, Request *request) {
    const uint8_t *fields[4];
    size_t lengths[4], count = 0, start = 0;
    if (length == 0 || length > MAX_FRAME || bytes[length - 1] != '\n') return INVALID_REQUEST;
    for (size_t i = 0; i < length; ++i) {
        if (bytes[i] != '\n') continue;
        if (count == 4) return INVALID_REQUEST;
        fields[count] = bytes + start;
        lengths[count++] = i - start;
        start = i + 1;
    }
    if (count < 3 || !equal_field(fields[0], lengths[0], "SOVEREIGN-KEYCHAIN/1")) return INVALID_REQUEST;
    if (equal_field(fields[1], lengths[1], "LOAD")) request->store = false;
    else if (equal_field(fields[1], lengths[1], "STORE")) request->store = true;
    else return INVALID_REQUEST;
    if (count != (request->store ? 4U : 3U)) return INVALID_REQUEST;
    if (equal_field(fields[2], lengths[2], "openai")) request->provider = 0;
    else if (equal_field(fields[2], lengths[2], "anthropic")) request->provider = 1;
    else if (equal_field(fields[2], lengths[2], "kimi")) request->provider = 2;
    else return INVALID_REQUEST;
    if (request->store) {
        if (!valid_secret(fields[3], lengths[3])) return INVALID_REQUEST;
        memcpy(request->secret, fields[3], lengths[3]);
        request->secret_length = lengths[3];
    }
    return OK;
}

static void clear_bytes(void *buffer, size_t length) {
    volatile uint8_t *p = buffer;
    while (length--) *p++ = 0; /* Best effort for our own buffers, not OS/CF/Python copies. */
}

static Result read_request(Request *request) {
    uint8_t bytes[MAX_FRAME + 1];
    size_t length = 0;
    Result result = INVALID_REQUEST;
    while (length <= MAX_FRAME) {
        ssize_t count = read(STDIN_FILENO, bytes + length, sizeof(bytes) - length);
        if (count < 0) {
            if (errno == EINTR) continue;
            break;
        }
        if (count == 0) {
            result = parse_request(bytes, length, request);
            break;
        }
        length += (size_t)count;
    }
    clear_bytes(bytes, sizeof(bytes));
    return result;
}

#ifdef SOVEREIGN_PROTOCOL_TESTING
static Result execute(const Request *request, uint8_t *secret, size_t *secret_length) {
    if (request->provider == 1) return DENIED;
    if (request->provider == 2) return UNSAFE_ACL;
    if (!request->store) {
        const char synthetic[] = "synthetic-protocol-key";
        *secret_length = sizeof(synthetic) - 1;
        memcpy(secret, synthetic, *secret_length);
    }
    return OK;
}
#else
static Result check_status(OSStatus status) {
    switch (status) {
        case errSecSuccess: return OK;
        case errSecItemNotFound: return MISSING;
        case errSecDuplicateItem: return EXISTS;
        case errSecUserCanceled: return CANCELLED;
        case errSecAuthFailed: return DENIED;
        default: return UNAVAILABLE;
    }
}

static CFStringRef provider_name(unsigned provider) {
    switch (provider) {
        case 0: return CFSTR("openai");
        case 1: return CFSTR("anthropic");
        default: return CFSTR("kimi"); /* Request parser restricts this to 0..2. */
    }
}

static Result login_keychain(SecKeychainRef *keychain) {
    if (getuid() == 0) return UNAVAILABLE;
    struct passwd *entry = getpwuid(getuid());
    if (!entry || !entry->pw_dir) return UNAVAILABLE;
    char path[PATH_MAX];
    int length = snprintf(path, sizeof(path), "%s/Library/Keychains/login.keychain-db", entry->pw_dir);
    if (length < 0 || (size_t)length >= sizeof(path)) return UNAVAILABLE;
    struct stat info;
    if (lstat(path, &info) != 0 || !S_ISREG(info.st_mode) || info.st_uid != getuid() || info.st_nlink != 1)
        return UNAVAILABLE;
    Result result = check_status(SecKeychainOpen(path, keychain));
    return result == OK && !*keychain ? UNAVAILABLE : result;
}

static Result acl_entries(SecAccessRef access, CFArrayRef *entries) {
    Result result = check_status(SecAccessCopyACLList(access, entries));
    if (result != OK) return result;
    if (!*entries || CFGetTypeID(*entries) != CFArrayGetTypeID() ||
        CFArrayGetCount(*entries) < 1 || CFArrayGetCount(*entries) > 16) return UNSAFE_ACL;
    for (CFIndex i = 0; i < CFArrayGetCount(*entries); ++i) {
        CFTypeRef item = CFArrayGetValueAtIndex(*entries, i);
        if (!item || CFGetTypeID(item) != SecACLGetTypeID()) return UNSAFE_ACL;
    }
    return OK;
}

static Result verify_access(SecAccessRef access) {
    CFArrayRef entries = NULL;
    Result result = acl_entries(access, &entries);
    bool decrypt = false, owner = false;
    if (result != OK) goto done;
    for (CFIndex i = 0; i < CFArrayGetCount(entries); ++i) {
        SecACLRef acl = (SecACLRef)CFArrayGetValueAtIndex(entries, i);
        CFArrayRef apps = NULL;
        CFStringRef description = NULL;
        SecKeychainPromptSelector prompt = 0;
        result = check_status(SecACLCopyContents(acl, &apps, &description, &prompt));
        bool empty = apps && CFGetTypeID(apps) == CFArrayGetTypeID() && CFArrayGetCount(apps) == 0;
        if (apps) CFRelease(apps);
        if (description) CFRelease(description);
        if (result != OK) goto done;
        if (!empty || !(prompt & kSecKeychainPromptRequirePassphase)) { result = UNSAFE_ACL; goto done; }
        CFArrayRef authorizations = SecACLCopyAuthorizations(acl);
        if (!authorizations || CFGetTypeID(authorizations) != CFArrayGetTypeID()) {
            if (authorizations) CFRelease(authorizations);
            result = UNSAFE_ACL;
            goto done;
        }
        CFRange range = CFRangeMake(0, CFArrayGetCount(authorizations));
        decrypt |= CFArrayContainsValue(authorizations, range, kSecACLAuthorizationDecrypt);
        owner |= CFArrayContainsValue(authorizations, range, kSecACLAuthorizationChangeACL);
        CFRelease(authorizations);
    }
    if (!decrypt || !owner) result = UNSAFE_ACL;
done:
    if (entries) CFRelease(entries);
    return result;
}

static Result access_for(unsigned provider, SecAccessRef *access) {
    CFStringRef description = CFStringCreateWithFormat(kCFAllocatorDefault, NULL,
        CFSTR("Sovereign Development: %@ API credential"), provider_name(provider));
    CFArrayRef empty = CFArrayCreate(kCFAllocatorDefault, NULL, 0, &kCFTypeArrayCallBacks);
    CFArrayRef entries = NULL;
    Result result = UNAVAILABLE;
    if (!description || !empty) goto done;
    result = check_status(SecAccessCreate(description, empty, access));
    if (result != OK) goto done;
    if (!*access) { result = UNAVAILABLE; goto done; }
    result = acl_entries(*access, &entries);
    if (result != OK) goto done;
    /* SecAccessCreate's safe entry defaults to all-app trust. Empty every entry explicitly. */
    for (CFIndex i = 0; i < CFArrayGetCount(entries); ++i) {
        result = check_status(SecACLSetContents((SecACLRef)CFArrayGetValueAtIndex(entries, i),
                                               empty, description, kSecKeychainPromptRequirePassphase));
        if (result != OK) goto done;
    }
    result = verify_access(*access);
done:
    if (entries) CFRelease(entries);
    if (empty) CFRelease(empty);
    if (description) CFRelease(description);
    return result;
}

static Result verify_item(CFTypeRef item) {
    if (!item || CFGetTypeID(item) != SecKeychainItemGetTypeID()) return UNAVAILABLE;
    SecAccessRef access = NULL;
    Result result = check_status(SecKeychainItemCopyAccess((SecKeychainItemRef)item, &access));
    if (result == OK) result = access ? verify_access(access) : UNSAFE_ACL;
    if (access) CFRelease(access);
    return result;
}

static CFMutableDictionaryRef identity(unsigned provider) {
    CFMutableDictionaryRef query = CFDictionaryCreateMutable(kCFAllocatorDefault, 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (query) {
        CFDictionarySetValue(query, kSecClass, kSecClassGenericPassword);
        CFDictionarySetValue(query, kSecAttrService, CFSTR("org.sovereign-os.development.api-credentials.v1"));
        CFDictionarySetValue(query, kSecAttrAccount, provider_name(provider));
    }
    return query;
}

static Result execute(const Request *request, uint8_t *secret, size_t *secret_length) {
    SecKeychainRef keychain = NULL;
    SecAccessRef access = NULL;
    CFMutableDictionaryRef query = NULL, exact = NULL;
    CFArrayRef keychains = NULL, items = NULL;
    CFDataRef value = NULL;
    CFTypeRef item = NULL, data = NULL;
    Result result = login_keychain(&keychain);
    if (result != OK) goto done;
    query = identity(request->provider);
    if (!query) { result = UNAVAILABLE; goto done; }
    if (request->store) {
        result = access_for(request->provider, &access);
        if (result != OK) goto done;
        value = CFDataCreate(kCFAllocatorDefault, request->secret, (CFIndex)request->secret_length);
        if (!value) { result = UNAVAILABLE; goto done; }
        CFDictionarySetValue(query, kSecUseKeychain, keychain);
        CFDictionarySetValue(query, kSecAttrAccess, access);
        CFDictionarySetValue(query, kSecValueData, value);
        CFDictionarySetValue(query, kSecReturnRef, kCFBooleanTrue);
        result = check_status(SecItemAdd(query, &item)); /* Create-only; never update/delete. */
        if (result == OK && verify_item(item) != OK) result = STORAGE_UNCERTAIN;
        goto done;
    }
    const void *keychain_values[] = {keychain};
    keychains = CFArrayCreate(kCFAllocatorDefault, keychain_values, 1, &kCFTypeArrayCallBacks);
    if (!keychains) { result = UNAVAILABLE; goto done; }
    CFDictionarySetValue(query, kSecMatchSearchList, keychains);
    CFDictionarySetValue(query, kSecMatchLimit, kSecMatchLimitOne);
    CFDictionarySetValue(query, kSecReturnRef, kCFBooleanTrue);
    result = check_status(SecItemCopyMatching(query, &item)); /* Reference only, no secret data. */
    if (result != OK) goto done;
    result = verify_item(item);
    if (result != OK) goto done;
    const void *item_values[] = {item};
    items = CFArrayCreate(kCFAllocatorDefault, item_values, 1, &kCFTypeArrayCallBacks);
    exact = CFDictionaryCreateMutable(kCFAllocatorDefault, 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    if (!items || !exact) { result = UNAVAILABLE; goto done; }
    CFDictionarySetValue(exact, kSecClass, kSecClassGenericPassword);
    CFDictionarySetValue(exact, kSecMatchItemList, items);
    CFDictionarySetValue(exact, kSecMatchLimit, kSecMatchLimitOne);
    CFDictionarySetValue(exact, kSecReturnData, kCFBooleanTrue);
    result = check_status(SecItemCopyMatching(exact, &data));
    if (result != OK) goto done;
    result = verify_item(item); /* Reject an Always Allow ACL mutation before returning any data. */
    if (result != OK) goto done;
    if (!data || CFGetTypeID(data) != CFDataGetTypeID()) { result = INVALID_SECRET; goto done; }
    CFIndex length = CFDataGetLength((CFDataRef)data);
    if (length < 1 || length > MAX_SECRET || !valid_secret(CFDataGetBytePtr((CFDataRef)data), (size_t)length)) {
        result = INVALID_SECRET;
        goto done;
    }
    *secret_length = (size_t)length;
    memcpy(secret, CFDataGetBytePtr((CFDataRef)data), *secret_length);
done:
    if (data) CFRelease(data);
    if (item) CFRelease(item);
    if (value) CFRelease(value);
    if (items) CFRelease(items);
    if (keychains) CFRelease(keychains);
    if (exact) CFRelease(exact);
    if (query) CFRelease(query);
    if (access) CFRelease(access);
    if (keychain) CFRelease(keychain);
    return result;
}
#endif

static bool write_all(const void *bytes, size_t length) {
    const uint8_t *p = bytes;
    while (length) {
        ssize_t count = write(STDOUT_FILENO, p, length);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) return false;
        p += count;
        length -= (size_t)count;
    }
    return true;
}

int main(int argc, char **argv) {
    (void)argv;
    if (argc != 1 || !pipe_descriptor(STDIN_FILENO) || !pipe_descriptor(STDOUT_FILENO)) return 64;
    alarm(50);
    struct rlimit core = {0, 0};
    Request request = {0};
    uint8_t secret[MAX_SECRET] = {0};
    size_t length = 0;
    Result result = setrlimit(RLIMIT_CORE, &core) == 0 ? read_request(&request) : UNAVAILABLE;
    if (result == OK) result = execute(&request, secret, &length);
    clear_bytes(&request, sizeof(request));
    bool written;
    if (result != OK) {
        const char *code = error_code(result);
        written = write_all(HEADER "ERROR\n", sizeof(HEADER "ERROR\n") - 1)
                  && write_all(code, strlen(code)) && write_all("\n", 1);
    } else if (length) {
        written = write_all(HEADER "OK\n", sizeof(HEADER "OK\n") - 1)
                  && write_all(secret, length) && write_all("\n", 1);
    } else written = write_all(HEADER "STORED\n", sizeof(HEADER "STORED\n") - 1);
    clear_bytes(secret, sizeof(secret));
    return written ? (result == OK ? 0 : 1) : 1;
}
