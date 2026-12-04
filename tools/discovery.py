"""Opt-in IPv4 LAN discovery. Announcements are untrusted hints, never credentials."""
import argparse
import ipaddress
import json
import secrets
import socket
import time

PROTOCOL="nexus-discovery-v1"
PORT=45879
MAX_PACKET=512

def encode(message):
    data=json.dumps(message,separators=(",",":"),ensure_ascii=True).encode("ascii")
    if len(data)>MAX_PACKET:raise ValueError("packet too large")
    return data

def decode(data):
    if len(data)>MAX_PACKET:return None
    try:
        msg=json.loads(data.decode("ascii"))
        if not isinstance(msg,dict) or msg.get("protocol")!=PROTOCOL:return None
        nonce=msg.get("nonce")
        if not isinstance(nonce,str) or len(nonce)!=32 or any(x not in "0123456789abcdef" for x in nonce):return None
        return msg
    except (ValueError,UnicodeError,RecursionError):return None

def serve(sock,tls_port,stop=None):
    if not 1<=tls_port<=65535:raise ValueError("invalid TLS port")
    sock.settimeout(0.25)
    last={}
    while stop is None or not stop.is_set():
        try:data,peer=sock.recvfrom(MAX_PACKET+1)
        except socket.timeout:continue
        msg=decode(data)
        if not msg or msg.get("type")!="query":continue
        now=time.monotonic()
        if now-last.get(peer[0],-100)<0.2:continue
        if len(last)>=1024:last={k:v for k,v in last.items() if now-v<2}
        if len(last)>=1024:continue
        last[peer[0]]=now
        sock.sendto(encode({"protocol":PROTOCOL,"type":"offer","nonce":msg["nonce"],"tls_port":tls_port}),peer)

def scan(target="255.255.255.255",port=PORT,duration=2.0):
    ipaddress.IPv4Address(target)
    if not 1<=port<=65535 or not 0.1<=duration<=10:raise ValueError("invalid scan settings")
    nonce=secrets.token_hex(16)
    results={}
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
        sock.bind(("0.0.0.0",0))
        sock.sendto(encode({"protocol":PROTOCOL,"type":"query","nonce":nonce}),(target,port))
        end=time.monotonic()+duration
        while len(results)<256:
            remaining=end-time.monotonic()
            if remaining<=0:break
            sock.settimeout(remaining)
            try:data,peer=sock.recvfrom(MAX_PACKET+1)
            except socket.timeout:break
            msg=decode(data)
            if not msg or msg.get("type")!="offer" or msg["nonce"]!=nonce or peer[1]!=port:continue
            p=msg.get("tls_port")
            if type(p) is not int or not 1<=p<=65535:continue
            results[(peer[0],p)]={"ip":peer[0],"tls_port":p,"verified":False}
    return [results[k] for k in sorted(results)]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="mode",required=True)
    announce=sub.add_parser("announce")
    announce.add_argument("--bind",default="127.0.0.1")
    announce.add_argument("--port",type=int,default=PORT)
    announce.add_argument("--tls-port",type=int,required=True)
    discover=sub.add_parser("scan")
    discover.add_argument("--target",default="255.255.255.255")
    discover.add_argument("--port",type=int,default=PORT)
    args=parser.parse_args()
    if args.mode=="scan":
        print(json.dumps(scan(args.target,args.port),indent=2))
    else:
        ipaddress.IPv4Address(args.bind)
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.bind((args.bind,args.port))
            print("Discovery enabled. No private data advertised. TLS authentication remains required.",flush=True)
            serve(sock,args.tls_port)
if __name__=="__main__":main()
