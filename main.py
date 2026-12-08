"""Tiếng Hàn So Easy Studio CLI."""
import argparse
import json
from studio.service import Service
from studio.scheduler import Scheduler

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--data",default="data")
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("serve"); sub.add_parser("worker"); sub.add_parser("jobs")
    sub.add_parser("questions")
    sub.add_parser('export-legacy-db',help='Xuất DB tương thích bản cũ, giữ nguyên DB hiện tại và tạm dừng lịch trong bản xuất').add_argument('file')
    m=sub.add_parser('memory',help='Bộ nhớ chống trùng bền vững')
    memory=m.add_subparsers(dest='memory_action',required=True)
    memory.add_parser('status')
    for action in ('export','import'):
        memory.add_parser(action).add_argument('file',help='JSONL backup path')
    d=sub.add_parser("daily"); d.add_argument("--count",type=int,default=6)
    g=sub.add_parser("generate")
    g.add_argument("--topic",required=True);g.add_argument("--level",default="TOPIK 1")
    g.add_argument("--count",type=int,default=6)
    a=sub.add_parser("approve");a.add_argument("ids",nargs="+")
    r=sub.add_parser("render");r.add_argument("ids",nargs="+")
    r.add_argument("--theme",choices=["hanji","blue","sejong"],default="hanji")
    r.add_argument("--width",type=int,choices=[540,1080],default=540)
    r.add_argument("--voice",action="store_true",help="Online Vietnamese and Korean narration")
    s=sub.add_parser("schedule")
    s.add_argument("--video",required=True);s.add_argument("--caption",required=True)
    s.add_argument("--at",required=True)
    args=parser.parse_args()
    if args.command=='export-legacy-db':
        from pathlib import Path
        from studio.publication_schema import export_legacy_database
        result=export_legacy_database(Path(args.data)/'studio.sqlite3',args.file)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return
    if args.command=="serve":
        from studio.webapp import serve_data
        serve_data(args.data);return
    if args.command=="worker":
        from studio.instance_lock import instance_lock
        from contextlib import ExitStack
        from pathlib import Path
        root=Path(args.data).resolve()
        root.mkdir(parents=True,exist_ok=True)
        with ExitStack() as stack:
            try:
                stack.enter_context(instance_lock(root / "studio.instance.lock"))
            except OSError as exc:
                parser.exit(1, str(exc) + "\n")
            service=Service(root)
            service.store.recover_incomplete_runs()
            Scheduler(service.store).run()
        return
    service=Service(args.data)
    if args.command=="daily": result=service.daily(count=args.count)
    elif args.command=="generate": result=service.generate(args.topic,args.level,args.count)
    elif args.command=="approve":
        service.approve_questions(args.ids);result={"approved":args.ids}
    elif args.command=="render":
        result={"video":service.render_approved(args.ids,args.theme,width=args.width,with_voice=args.voice)}
    elif args.command=="schedule":
        result={"job_id":service.schedule(args.video,args.caption,args.at)}
    elif args.command=="questions": result=service.store.list_questions()
    elif args.command=='memory':
        if args.memory_action=='status':result=service.store.memory_stats()
        elif args.memory_action=='export':result=service.store.export_memory(args.file)
        else:result=service.store.import_memory(args.file)
    else: result=service.store.list_jobs()
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":main()
