"""No-install offline CLI. It never submits context to an agent."""
import argparse
import os
from pathlib import Path
import sys
from .common import PARAMETERS, Refused, SECRET
from .git import Git
from .read import Reader
from .select import Selection
from .package import build

class Parser(argparse.ArgumentParser):
    def error(self,message):raise Refused(2,'Invalid command-line arguments; use --help.')

def parser():
    fixed=' Fixed parameter defaults: '+', '.join(k+'='+str(v) for k,v in PARAMETERS.items())+'. Cardinality: targets8, reasons8, findings20, conflicts20/sides16, missing64, testfiles20/names30-per-file60-total, omitted20, sourceoutline200, sourcepaths512bytes, symbols256bytes, sources512, obligations200.'
    p=Parser(description='Offline pinned Sovereign Git context. Source restriction: intentionally non-sensitive Sovereign repository content only. Not a privacy control or approval token.',
        epilog='Limits: 5000 tree entries, 64 MiB blob bytes, 262144 bytes/blob, 30s/Git call, 120s/Git run; 32 anchors, 4 obligation targets/anchor. Exit codes: 0 produced, 1 internal, 2 arguments/task, 3 missing input, 4 mandatory evidence/bounds, 5 unsafe Git/limits, 6 disclosure. No stdout on errors.'+fixed)
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--task');g.add_argument('--task-file')
    p.add_argument('--repo',default='.');p.add_argument('--rev',default='HEAD');p.add_argument('--candidate')
    p.add_argument('--max-output-bytes',type=int,default=49152,help='16384–262144; default 49152')
    p.add_argument('--max-items',type=int,default=40,help='1–200; default40')
    p.add_argument('--format',choices=('json','md'),default='md');p.add_argument('--out',help='Exclusive new file outside repository, existing parent required')
    return p

def main(argv=None):
    created=None
    try:
        args=parser().parse_args(argv)
        if not 16384<=args.max_output_bytes<=262144 or not 1<=args.max_items<=200:raise Refused(2,'Output parameters are out of range.')
        if args.task_file:
            try:
                with open(args.task_file,'rb') as f:raw=f.read(8005)
                if len(raw)>8004:raise Refused(2,'Task file exceeds input limit.')
                task=raw.decode('utf-8')
                if task.endswith('\n'):task=task[:-1]
            except (OSError,UnicodeError):raise Refused(2,'Task file could not be read as UTF-8.') from None
        else:task=args.task
        if not task or len(task)>2000 or '\0' in task or SECRET.search(task):raise Refused(2,'Task is invalid or matches a credential pattern.')
        if sys.version_info[:2] not in ((3,11),(3,12),(3,13)):raise Refused(5,'CPython 3.11–3.13 is required.')
        git=Git(args.repo);observations=git.preflight();observations['python_version']='%d.%d'%sys.version_info[:2]
        target=git.resolve(args.rev);candidate=git.resolve(args.candidate) if args.candidate else None
        reader=Reader(git,target,candidate)
        params=dict(PARAMETERS,max_output_bytes=args.max_output_bytes,max_items=args.max_items)
        selection=Selection(reader,task,params)
        _,serialized,markdown=build(selection,observations)
        output=serialized if args.format=='json' else markdown
        if args.out:
            destination=Path(args.out)
            # Resolve parent symlinks before checking scope; dangling targets still fail exclusive creation.
            if not destination.parent.is_dir():raise Refused(2,'Output parent does not exist.')
            parent=destination.parent.resolve(strict=True);resolved=parent/destination.name
            root=Path(git.text('rev-parse','--show-toplevel')) if observations['repository_kind']=='work_tree' else git.repo
            if resolved==root or root in resolved.parents:raise Refused(2,'Output must be outside the repository.')
            try:
                fd=os.open(resolved,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);created=resolved
                with os.fdopen(fd,'w',encoding='utf-8',newline='') as f:f.write(output)
                created=None
            except OSError:raise Refused(2,'Output cannot be created exclusively.') from None
        else:sys.stdout.write(output)
        return 0
    except Refused as exc:
        print(exc.message,file=sys.stderr);return exc.code
    except (Exception,KeyboardInterrupt):
        print('Internal error; no package was produced.',file=sys.stderr);return 1
    finally:
        if created is not None:
            try:created.unlink()
            except OSError:pass

if __name__=='__main__':raise SystemExit(main())
