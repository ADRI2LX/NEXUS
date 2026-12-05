//! Explicit one-shot TLS batch transfer. No automatic discovery trust.
use crate::{bundle::{Bundle,MAX_BUNDLE},valid_id};
use rustls::{ClientConfig,ClientConnection,ServerConfig,ServerConnection,RootCertStore,StreamOwned,server::WebPkiClientVerifier,pki_types::{CertificateDer,PrivateKeyDer,ServerName}};
use std::{io::{self,Read,Write},net::{SocketAddr,SocketAddrV4,TcpListener,TcpStream},sync::Arc,time::{Duration,Instant}};
use serde::Deserialize;
const MAGIC:&[u8;8]=b"NEXBND01";
const ACK_MAGIC:&[u8;8]=b"NEXBND02";
const SAVED:&[u8;8]=b"NEXSAVE1";
pub const MAX_PROFILE:usize=65536;
fn invalid(msg:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,msg)}
fn error(e:impl std::fmt::Display)->io::Error{io::Error::other(e.to_string())}
fn certs(pem:&str)->io::Result<Vec<CertificateDer<'static>>>{
    if pem.len()>32768{return Err(invalid("certificate input too large"));}
    let v=rustls_pemfile::certs(&mut pem.as_bytes()).collect::<Result<Vec<_>,_>>()?;
    if v.is_empty()||v.len()>8{return Err(invalid("invalid certificate chain"));}Ok(v)
}
fn key(pem:&str)->io::Result<PrivateKeyDer<'static>>{
    if pem.len()>16384{return Err(invalid("key input too large"));}
    rustls_pemfile::private_key(&mut pem.as_bytes())?.ok_or_else(||invalid("missing private key"))
}
fn roots(pem:&str)->io::Result<RootCertStore>{
    let mut r=RootCertStore::empty();for c in certs(pem)?{r.add(c).map_err(error)?;}Ok(r)
}
fn local(addr:SocketAddr)->bool{
    match addr{SocketAddr::V4(a)=>a.port()!=0&&(a.ip().is_private()||a.ip().is_loopback()||a.ip().is_link_local()),_=>false}
}
struct Deadline{socket:TcpStream,end:Instant}
impl Deadline{
    fn new(socket:TcpStream)->Self{Self{socket,end:Instant::now()+Duration::from_secs(30)}}
    fn remaining(&self)->io::Result<Duration>{
        let d=self.end.saturating_duration_since(Instant::now());
        if d.is_zero(){return Err(io::Error::new(io::ErrorKind::TimedOut,"transfer deadline"));}
        Ok(d.min(Duration::from_secs(10)))
    }
}
impl Read for Deadline{
    fn read(&mut self,b:&mut [u8])->io::Result<usize>{self.socket.set_read_timeout(Some(self.remaining()?))?;self.socket.read(b)}
}
impl Write for Deadline{
    fn write(&mut self,b:&[u8])->io::Result<usize>{self.socket.set_write_timeout(Some(self.remaining()?))?;self.socket.write(b)}
    fn flush(&mut self)->io::Result<()>{self.socket.set_write_timeout(Some(self.remaining()?))?;self.socket.flush()}
}
fn pin_matches(chain:Option<&[CertificateDer<'_>]>,pin:&str)->bool{
    valid_id(pin)&&chain.and_then(|v|v.first()).is_some_and(|c|blake3::hash(c.as_ref()).to_hex().as_str()==pin)
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Profile{pub endpoint:String,pub hostname:String,pub ca_pem:String,pub client_cert_pem:String,pub client_key_pem:String}
impl Profile{
    pub fn parse(data:&[u8])->io::Result<Self>{
        if data.len()>MAX_PROFILE{return Err(invalid("profile too large"));}
        let p:Self=serde_json::from_slice(data).map_err(io::Error::other)?;
        p.endpoint()?;Ok(p)
    }
    fn endpoint(&self)->io::Result<SocketAddr>{
        let addr:SocketAddrV4=self.endpoint.parse().map_err(|_|invalid("expected private IPv4 endpoint"))?;
        if !local(addr.into()){return Err(invalid("private IPv4 only"));}
        Ok(addr.into())
    }
}
/// Private server configuration; approval of the receiver is supplied separately.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SenderProfile{pub bind:String,pub ca_pem:String,pub server_cert_pem:String,pub server_key_pem:String}
impl SenderProfile{
    pub fn parse(data:&[u8])->io::Result<Self>{
        if data.len()>MAX_PROFILE{return Err(invalid("profile too large"));}
        let p:Self=serde_json::from_slice(data).map_err(io::Error::other)?;
        p.endpoint()?;Ok(p)
    }
    fn endpoint(&self)->io::Result<SocketAddr>{
        let addr:SocketAddrV4=self.bind.parse().map_err(|_|invalid("expected explicit private IPv4 bind"))?;
        if !local(addr.into()){return Err(invalid("private IPv4 bind only"));}
        Ok(addr.into())
    }
}
pub fn serve_profile(profile:&SenderProfile,data:&[u8],client_pin:&str)->io::Result<()>{
    serve_profile_report(profile,data,client_pin).map(|_|())
}
pub fn serve_profile_report(profile:&SenderProfile,data:&[u8],client_pin:&str)->io::Result<bool>{
    if !valid_id(client_pin){return Err(invalid("invalid approved client pin"));}
    serve_one_report(TcpListener::bind(profile.endpoint()?)?,data,&profile.ca_pem,&profile.server_cert_pem,&profile.server_key_pem,client_pin)
}
pub fn receive(profile:&Profile,server_pin:&str)->io::Result<Vec<u8>>{
    receive_inner(profile,server_pin,false,|data|Ok(data.to_vec())).map(|(data,_)|data)
}
/// New protocol acknowledges the exact batch only after the caller has saved it.
pub fn receive_saved<T>(profile:&Profile,server_pin:&str,save:impl FnOnce(&[u8])->io::Result<T>)->io::Result<(T,bool)>{
    receive_inner(profile,server_pin,true,save)
}
fn receive_inner<T>(profile:&Profile,server_pin:&str,ack:bool,save:impl FnOnce(&[u8])->io::Result<T>)->io::Result<(T,bool)>{
    if !valid_id(server_pin){return Err(invalid("invalid independently approved server pin"));}
    let addr=profile.endpoint()?;
    let name=ServerName::try_from(profile.hostname.clone()).map_err(error)?;
    let config=Arc::new(ClientConfig::builder().with_root_certificates(roots(&profile.ca_pem)?).with_client_auth_cert(certs(&profile.client_cert_pem)?,key(&profile.client_key_pem)?).map_err(error)?);
    let mut socket=Deadline::new(TcpStream::connect_timeout(&addr,Duration::from_secs(10))?);
    let mut conn=ClientConnection::new(config,name).map_err(error)?;
    while conn.is_handshaking(){conn.complete_io(&mut socket)?;}
    if !pin_matches(conn.peer_certificates(),server_pin){return Err(invalid("server certificate pin mismatch"));}
    let mut stream=StreamOwned::new(conn,socket);
    stream.write_all(if ack{ACK_MAGIC}else{MAGIC})?;stream.flush()?;
    let mut header=[0;4];stream.read_exact(&mut header)?;
    let size=u32::from_be_bytes(header) as usize;
    if size==0||size>MAX_BUNDLE{return Err(invalid("invalid bundle length"));}
    let mut data=vec![0;size];stream.read_exact(&mut data)?;
    Bundle::parse(&data)?;
    let result=save(&data)?;
    // Import may have succeeded even if the acknowledgement cannot be delivered.
    let acknowledged=ack&&stream.write_all(SAVED).and_then(|_|stream.write_all(blake3::hash(&data).as_bytes())).and_then(|_|stream.flush()).is_ok();
    Ok((result,acknowledged))
}
/// Serve exactly one connection, with mutual TLS and a separately approved client pin.
/// Caller selects the exact batch; no directory browsing or inventory protocol.
pub fn serve_one(listener:TcpListener,data:&[u8],ca:&str,cert:&str,private_key:&str,client_pin:&str)->io::Result<()>{
    serve_one_report(listener,data,ca,cert,private_key,client_pin).map(|_|())
}
pub fn serve_one_report(listener:TcpListener,data:&[u8],ca:&str,cert:&str,private_key:&str,client_pin:&str)->io::Result<bool>{
    Bundle::parse(data)?;
    if !valid_id(client_pin)||!local(listener.local_addr()?){return Err(invalid("explicit private IPv4 bind and client pin required"));}
    let verifier=WebPkiClientVerifier::builder(Arc::new(roots(ca)?)).build().map_err(error)?;
    let config=Arc::new(ServerConfig::builder().with_client_cert_verifier(verifier).with_single_cert(certs(cert)?,key(private_key)?).map_err(error)?);
    listener.set_nonblocking(true)?;
    eprintln!("Ready for one approved connection");
    let end=Instant::now()+Duration::from_secs(120);
    let (socket,addr)=loop{
        if Instant::now()>=end{return Err(io::Error::new(io::ErrorKind::TimedOut,"no client connected"));}
        match listener.accept(){
            Ok(pair)=>break pair,
            Err(e) if e.kind()==io::ErrorKind::WouldBlock=>std::thread::sleep(Duration::from_millis(50)),
            Err(e)=>return Err(e)
        }
    };
    if !local(addr){return Err(invalid("non-local client"));}
    socket.set_nonblocking(false)?;
    let mut socket=Deadline::new(socket);
    let mut conn=ServerConnection::new(config).map_err(error)?;
    while conn.is_handshaking(){conn.complete_io(&mut socket)?;}
    if !pin_matches(conn.peer_certificates(),client_pin){return Err(invalid("client certificate pin mismatch"));}
    let mut stream=StreamOwned::new(conn,socket);
    let mut magic=[0;8];stream.read_exact(&mut magic)?;
    if &magic!=MAGIC&& &magic!=ACK_MAGIC{return Err(invalid("unknown bundle protocol"));}
    stream.write_all(&(data.len() as u32).to_be_bytes())?;
    stream.write_all(data)?;stream.flush()?;
    if &magic==MAGIC{return Ok(false);}
    let mut receipt=[0u8;40];
    // Lack of receipt is not a claim that saving failed. Peer reports its own save.
    if stream.read_exact(&mut receipt).is_err(){return Ok(false);}
    Ok(&receipt[..8]==SAVED && &receipt[8..]==blake3::hash(data).as_bytes())
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn profile_rejects_public_and_invalid(){
        for endpoint in ["8.8.8.8:443","0.0.0.0:7878","127.0.0.1:0","::1","localhost:7878"]{
            let p=Profile{endpoint:endpoint.into(),hostname:"localhost".into(),ca_pem:String::new(),client_cert_pem:String::new(),client_key_pem:String::new()};
            assert!(p.endpoint().is_err());
            let p=SenderProfile{bind:endpoint.into(),ca_pem:String::new(),server_cert_pem:String::new(),server_key_pem:String::new()};assert!(p.endpoint().is_err());
        }
    }
}
