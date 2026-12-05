"""Create dedicated short-lived local TLS profiles offline. Keep each private."""
import argparse
import ipaddress
import json
import os
import pathlib
import shutil
import subprocess
import tempfile

def make_pair(binary,endpoint,output,days=7):
    ip,port=endpoint.rsplit(":",1)
    ip=ipaddress.IPv4Address(ip)
    private=any(ip in ipaddress.IPv4Network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","169.254.0.0/16","127.0.0.0/8"))
    if not private or not port.isdecimal() or not 1<=int(port)<=65535 or not 1<=days<=30:raise ValueError("private IPv4:port, 1–30 days required")
    endpoint=f"{ip}:{int(port)}"
    binary=pathlib.Path(binary).resolve(strict=True)
    output=pathlib.Path(output).absolute()
    output.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(prefix="nexus-pair-") as name:
            root=pathlib.Path(name)
            def ssl(*args):
                subprocess.run(["openssl",*args],cwd=root,check=True,capture_output=True,timeout=30)
            ssl("req","-x509","-newkey","rsa:2048","-nodes","-keyout","ca.key","-out","ca.pem","-subj","/CN=NEXUS Private Pair CA","-days",str(days),"-addext","basicConstraints=critical,CA:TRUE","-addext","keyUsage=critical,keyCertSign,cRLSign")
            for role,eku in (("server","serverAuth"),("client","clientAuth")):
                ssl("req","-new","-newkey","rsa:2048","-nodes","-keyout",role+".key","-out",role+".csr","-subj","/CN=NEXUS "+role)
                ext="basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage="+eku+"\n"
                if role=="server":ext+="subjectAltName=IP:"+str(ip)+"\n"
                (root/(role+".ext")).write_text(ext,encoding="ascii")
                ssl("x509","-req","-in",role+".csr","-CA","ca.pem","-CAkey","ca.key","-CAcreateserial","-out",role+".pem","-days",str(days),"-extfile",role+".ext")
            def read(name):return (root/name).read_text(encoding="ascii")
            def pin(role):
                return subprocess.run([str(binary),"certificate-fingerprint",str(root/(role+".pem"))],check=True,capture_output=True,text=True,timeout=20).stdout.strip()
            def write(name,data):
                fd=os.open(output/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(data,f,indent=2);f.flush();os.fsync(f.fileno())
            write("sender.json",{"bind":endpoint,"ca_pem":read("ca.pem"),"server_cert_pem":read("server.pem"),"server_key_pem":read("server.key")})
            write("receiver.json",{"endpoint":endpoint,"hostname":str(ip),"ca_pem":read("ca.pem"),"client_cert_pem":read("client.pem"),"client_key_pem":read("client.key")})
            public={"endpoint":endpoint,"server_pin":pin("server"),"client_pin":pin("client"),"valid_days":days}
            write("fingerprints.json",public)
            return public
    except BaseException:
        # Directory was created by this invocation; never overwrite an existing pair.
        shutil.rmtree(output)
        raise

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",required=True);p.add_argument("--endpoint",required=True);p.add_argument("--output",required=True);p.add_argument("--days",type=int,default=7)
    a=p.parse_args();print(json.dumps(make_pair(a.binary,a.endpoint,a.output,a.days),indent=2))
if __name__=="__main__":main()
