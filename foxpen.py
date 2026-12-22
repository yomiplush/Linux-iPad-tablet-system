#!/usr/bin/env python3
import argparse, json, os, struct, subprocess as sp, threading, time
from contextlib import ExitStack

def monitor():
    monitors = json.loads(sp.check_output(['hyprctl','-j','monitors']))
    if len(monitors)!=1 or monitors[0]['transform']!=0:
        raise SystemExit("Use one unrotated Hyprland monitor")
    return monitors[0]['name']

def tablet():
    from evdev import UInput, AbsInfo, ecodes as e
    def axis(k,n,r):
        return k, AbsInfo(0,0,n,0,0,r)
    return UInput({e.EV_KEY:[e.BTN_TOOL_PEN,e.BTN_TOUCH,e.BTN_STYLUS],
                   e.EV_ABS:[axis(e.ABS_X,32767,128),axis(e.ABS_Y,32767,160),
                             axis(e.ABS_PRESSURE,4095,0)]},
                  name="FoxPen USB Tablet", bustype=e.BUS_USB,
                  input_props=[e.INPUT_PROP_DIRECT])

def sample(line,gamma):
    name,*values=line.split()
    if name!=b'P' or len(values)!=4 or values[3] not in (b'0',b'1'):
        raise ValueError('Invalid sample')
    x,y,p=map(float,values[:3])
    if not all(0<=v<=1 for v in (x,y,p)):
        raise ValueError('Out of bounds')
    down=int(values[3])
    return round(32767*x),round(32767*y),max(1,round(4095*p**gamma)) if down else 0,down

def emit(ui,data):
    from evdev import ecodes as e
    x,y,p,d=data
    ui.write(e.EV_KEY,e.BTN_TOUCH,d)
    ui.write(e.EV_KEY,e.BTN_TOOL_PEN,d)
    ui.write(e.EV_ABS,e.ABS_X,x)
    ui.write(e.EV_ABS,e.ABS_Y,y)
    ui.write(e.EV_ABS,e.ABS_PRESSURE,p)
    ui.syn()

def frame(data):
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9') or len(data)>16000000:
        raise ValueError("Invalid JPEG")
    return struct.pack('!I',len(data))+data

def receive(stream,ready,stop,ui,gamma):
    last=(0,0)
    try:
        while not stop.is_set():
            line=stream.readline(160)
            if not line: break
            if line==b'OK\n':
                ready.set()
                continue
            if not line.endswith(b'\n'): raise ValueError("Packet too long")
            point=sample(line,gamma)
            last=point[:2]
            if ui is None: print(*point,flush=True)
            else: emit(ui,point)
    finally:
        stop.set()
        ready.set()
        if ui is not None: emit(ui,(*last,0,0))

def run():
    parser=argparse.ArgumentParser()
    parser.add_argument('--probe',action='store_true',help='Print pen data without injecting input')
    parser.add_argument('--fps',type=int,choices=range(1,61),default=24)
    parser.add_argument('--gamma',type=float,default=1.0)
    args=parser.parse_args()
    if not .2<=args.gamma<=4: parser.error("gamma 0.2 to 4")
    if os.geteuid()==0: raise SystemExit('Run as desktop user')
    output=monitor()
    ids=sp.check_output(['idevice_id','-l']).decode().split()
    if len(ids)!=1: raise SystemExit('Connect one unlocked iPad via USB')
    with ExitStack() as stack:
        ui=None if args.probe else tablet()
        if ui is not None: stack.callback(ui.close)
        proc=stack.enter_context(sp.Popen(['inetcat','-u',ids[0],'49321'],stdin=sp.PIPE,stdout=sp.PIPE))
        stack.callback(proc.terminate)
        import select
        if not select.select([proc.stdout],[],[],8)[0]: raise SystemExit('iPad timeout')
        hello=proc.stdout.readline(64)
        if not hello.startswith(b'FOX1 ') or len(hello)!=12 or not hello[5:11].isdigit():
            raise SystemExit('Start FoxPen on iPad and retry')
        if input('iPad に表示された6桁の番号 > ').encode()!=hello[5:11]:
            raise SystemExit('Code mismatch')
        ready,stop=threading.Event(),threading.Event()
        ready.set()
        t=threading.Thread(target=receive,args=(proc.stdout,ready,stop,ui,args.gamma),daemon=True)
        t.start()
        print('Streaming',output,'Ctrl+C to stop')
        try:
            while ready.wait(4) and not stop.is_set():
                ready.clear()
                start=time.monotonic()
                data=sp.check_output(['grim','-o',output,'-s','1','-t','jpeg','-q','80','-'],timeout=3)
                proc.stdin.write(frame(data))
                proc.stdin.flush()
                stop.wait(max(0,1/args.fps-time.monotonic()+start))
        finally:
            stop.set()
            proc.terminate()
            t.join(2)
if __name__=='__main__':
    try: run()
    except (KeyboardInterrupt,BrokenPipeError): pass
