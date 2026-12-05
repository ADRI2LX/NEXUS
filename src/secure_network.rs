//! Mutual TLS transport; both peers require certificates issued by the configured CA.
use crate::network::{configure,serve_protocol,pull_protocol};
use rustls::{ClientConfig,ClientConnection,ServerConfig,ServerConnection,RootCertStore,StreamOwned,server::WebPkiClientVerifier,pki_types::{CertificateDer,PrivateKeyDer,ServerName}};
use std::{fs::File,io::{self,BufReader},path::Path,net::{TcpListener,TcpStream,SocketAddr},sync::Arc,time::Duration};
fn error(e:impl std::fmt::Display)->io::Error{io::Error::other(e.to_string())}
fn certs(path:&Path)->io::Result<Vec<CertificateDer<'static>>>{
    let mut file=BufReader::new(File::open(path)?);
    let certificates=rustls_pemfile::certs(&mut file).collect::<Result<Vec<_>,_>>()?;
    if certificates.is_empty(){return Err(crate::invalid("no certificates"));}
    Ok(certificates)
}
pub fn certificate_digest(path:&Path)->io::Result<[u8;32]>{
    let certificates=certs(path)?;
    Ok(*blake3::hash(certificates[0].as_ref()).as_bytes())
}
fn key(path:&Path)->io::Result<PrivateKeyDer<'static>>{
    rustls_pemfile::private_key(&mut BufReader::new(File::open(path)?))?.ok_or_else(||crate::invalid("no private key"))
}
fn roots(path:&Path)->io::Result<RootCertStore>{
    let mut roots=RootCertStore::empty();
    for cert in certs(path)?{roots.add(cert).map_err(error)?;}
    Ok(roots)
}
pub fn serve(listener:TcpListener,root:&Path,ca:&Path,cert:&Path,private_key:&Path)->io::Result<()>{
    let verifier=WebPkiClientVerifier::builder(Arc::new(roots(ca)?)).build().map_err(error)?;
    let config=Arc::new(ServerConfig::builder().with_client_cert_verifier(verifier).with_single_cert(certs(cert)?,key(private_key)?).map_err(error)?);
    for socket in listener.incoming(){
        let result=(||->io::Result<()>{
            let socket=socket?;
            configure(&socket)?;
            let conn=ServerConnection::new(config.clone()).map_err(error)?;
            serve_protocol(&mut StreamOwned::new(conn,socket),root)
        })();
        if let Err(e)=result{eprintln!("TLS session rejected: {e}");}
    }
    Ok(())
}
pub fn pull(addr:SocketAddr,name:&str,root:&Path,ca:&Path,cert:&Path,private_key:&Path)->io::Result<usize>{
    let config=Arc::new(ClientConfig::builder().with_root_certificates(roots(ca)?).with_client_auth_cert(certs(cert)?,key(private_key)?).map_err(error)?);
    let name=ServerName::try_from(name.to_owned()).map_err(error)?;
    let socket=TcpStream::connect_timeout(&addr,Duration::from_secs(10))?;
    configure(&socket)?;
    let conn=ClientConnection::new(config,name).map_err(error)?;
    pull_protocol(&mut StreamOwned::new(conn,socket),root)
}

const LIBRARY_MAGIC:&[u8;8]=b"NEXLIB01";
/// Serve a private, verified snapshot containing only explicitly selected history.
pub fn serve_selection(listener:TcpListener,source:&crate::history::History,heads:&[String],ca:&Path,cert:&Path,private_key:&Path)->io::Result<()>{
    serve_selection_policy(listener,source,heads,ca,cert,private_key,None)
}
/// Restrict the selection to explicitly approved client certificates.
pub fn serve_selection_managed(listener:TcpListener,source:&crate::history::History,heads:&[String],ca:&Path,cert:&Path,private_key:&Path,registry:&Path)->io::Result<()>{
    crate::peers::list(registry)?;
    serve_selection_policy(listener,source,heads,ca,cert,private_key,Some(registry))
}
fn serve_selection_policy(listener:TcpListener,source:&crate::history::History,heads:&[String],ca:&Path,cert:&Path,private_key:&Path,registry:Option<&Path>)->io::Result<()>{
    use std::io::{Read,Write};
    let temp=tempfile::tempdir()?;
    let snapshot=crate::history::History{objects:temp.path().join("objects"),revisions:temp.path().join("revisions")};
    std::fs::create_dir_all(&snapshot.objects)?;
    std::fs::create_dir_all(&snapshot.revisions)?;
    crate::exchange::transfer(source,&snapshot,heads)?;
    let audit=crate::audit::inspect(&snapshot)?;
    if !audit.issues.is_empty()||audit.orphan_objects!=0||audit.objects>4096||audit.revisions>4096{return Err(crate::invalid("invalid or oversized sharing snapshot"));}
    let verifier=WebPkiClientVerifier::builder(Arc::new(roots(ca)?)).build().map_err(error)?;
    let config=Arc::new(ServerConfig::builder().with_client_cert_verifier(verifier).with_single_cert(certs(cert)?,key(private_key)?).map_err(error)?);
    for socket in listener.incoming(){
        let result=(||->io::Result<()>{
            let mut socket=socket?;configure(&socket)?;
            let mut conn=ServerConnection::new(config.clone()).map_err(error)?;
            if let Some(registry)=registry{
                while conn.is_handshaking(){conn.complete_io(&mut socket)?;}
                let peer=conn.peer_certificates().and_then(|chain|chain.first()).ok_or_else(||crate::invalid("missing client certificate"))?;
                let fingerprint=blake3::hash(peer.as_ref()).to_hex().to_string();
                if !crate::peers::certificate_allowed(registry,&fingerprint)?{
                    return Err(io::Error::new(io::ErrorKind::PermissionDenied,"client certificate not approved"));
                }
            }
            let mut stream=StreamOwned::new(conn,socket);
            let mut magic=[0;8];stream.read_exact(&mut magic)?;
            if &magic!=LIBRARY_MAGIC{return Err(crate::invalid("unknown library protocol"));}
            stream.write_all(LIBRARY_MAGIC)?;stream.flush()?;
            serve_protocol(&mut stream,&snapshot.objects)?;
            serve_protocol(&mut stream,&snapshot.revisions)
        })();
        if let Err(e)=result{eprintln!("selection session rejected: {e}");}
    }
    Ok(())
}
#[derive(serde::Serialize)]
pub struct SelectionReport{
    pub imported:usize,
    pub attempts:usize,
    pub objects:crate::network::TransferStats,
    pub revisions:crate::network::TransferStats,
}
/// Download into a fresh staging library, audit it, then import signed revisions.
/// No old staging contents can accidentally enter the destination.
pub fn pull_selection(addr:SocketAddr,name:&str,dest:&crate::history::History,ca:&Path,cert:&Path,private_key:&Path)->io::Result<SelectionReport>{
    let temp=tempfile::tempdir()?;
    let stage=crate::history::History{objects:temp.path().join("objects"),revisions:temp.path().join("revisions")};
    pull_selection_cached(addr,name,dest,&stage,ca,cert,private_key)
}
/// Cache is caller-owned and must be private, dedicated to a single selection, and quiescent.
pub fn pull_selection_cached(addr:SocketAddr,name:&str,dest:&crate::history::History,stage:&crate::history::History,ca:&Path,cert:&Path,private_key:&Path)->io::Result<SelectionReport>{
    pull_selection_retry(addr,name,dest,stage,ca,cert,private_key,1)
}
/// Retry only transient transport failures, with a bounded exponential delay.
pub fn pull_selection_retry(addr:SocketAddr,name:&str,dest:&crate::history::History,stage:&crate::history::History,ca:&Path,cert:&Path,private_key:&Path,max_attempts:usize)->io::Result<SelectionReport>{
    pull_selection_with_pin(addr,name,dest,stage,ca,cert,private_key,max_attempts,None)
}
/// Require an independently approved TLS leaf certificate, in addition to CA and hostname validation.
pub fn pull_selection_pinned(addr:SocketAddr,name:&str,dest:&crate::history::History,stage:&crate::history::History,ca:&Path,cert:&Path,private_key:&Path,max_attempts:usize,expected:&str)->io::Result<SelectionReport>{
    if !crate::valid_id(expected){return Err(crate::invalid("expected 64 lowercase hexadecimal certificate fingerprint"));}
    pull_selection_with_pin(addr,name,dest,stage,ca,cert,private_key,max_attempts,Some(expected))
}
fn pull_selection_with_pin(addr:SocketAddr,name:&str,dest:&crate::history::History,stage:&crate::history::History,ca:&Path,cert:&Path,private_key:&Path,max_attempts:usize,expected:Option<&str>)->io::Result<SelectionReport>{
    use std::io::{Read,Write};
    for p in [&stage.objects,&stage.revisions,&dest.objects,&dest.revisions]{
        std::fs::create_dir_all(p)?;
        if !std::fs::symlink_metadata(p)?.is_dir(){return Err(crate::invalid("store must be a real directory"));}
    }
    let paths=[&stage.objects,&stage.revisions,&dest.objects,&dest.revisions].iter().map(std::fs::canonicalize).collect::<Result<Vec<_>,_>>()?;
    for i in 0..paths.len(){for j in i+1..paths.len(){if paths[i].starts_with(&paths[j])||paths[j].starts_with(&paths[i]){return Err(crate::invalid("overlapping cache or library stores"));}}}
    let config=Arc::new(ClientConfig::builder().with_root_certificates(roots(ca)?).with_client_auth_cert(certs(cert)?,key(private_key)?).map_err(error)?);
    let name=ServerName::try_from(name.to_owned()).map_err(error)?;
    let ((objects,revisions),attempts)=retry(max_attempts,||{
        let mut socket=TcpStream::connect_timeout(&addr,Duration::from_secs(10)).map_err(transport_error)?;configure(&socket).map_err(transport_error)?;
        let mut conn=ClientConnection::new(config.clone(),name.clone()).map_err(error)?;
        if let Some(expected)=expected{
            while conn.is_handshaking(){conn.complete_io(&mut socket).map_err(transport_error)?;}
            let peer=conn.peer_certificates().and_then(|chain|chain.first()).ok_or_else(||crate::invalid("missing peer certificate"))?;
            if blake3::hash(peer.as_ref()).to_hex().as_str()!=expected{return Err(crate::invalid("peer certificate fingerprint mismatch"));}
        }
        let mut stream=Transport(StreamOwned::new(conn,socket));
        stream.write_all(LIBRARY_MAGIC)?;stream.flush()?;
        let mut magic=[0;8];stream.read_exact(&mut magic)?;
        if &magic!=LIBRARY_MAGIC{return Err(crate::invalid("unknown library protocol"));}
        let objects=crate::network::pull_reusing(&mut stream,&stage.objects,&dest.objects)?;
        let revisions=crate::network::pull_reusing(&mut stream,&stage.revisions,&dest.revisions)?;
        Ok((objects,revisions))
    },std::thread::sleep)?;
    let audit=crate::audit::inspect(stage)?;
    if !audit.issues.is_empty()||audit.orphan_objects!=0||audit.revisions==0{return Err(crate::invalid("received library failed audit"));}
    Ok(SelectionReport{imported:dest.import(stage)?,attempts,objects,revisions})
}

// Explicitly tag transport failures so disk errors never trigger automatic retries.
#[derive(Debug)]
struct Transient(io::Error);
impl std::fmt::Display for Transient{
    fn fmt(&self,f:&mut std::fmt::Formatter<'_>)->std::fmt::Result{write!(f,"{}",self.0)}
}
impl std::error::Error for Transient{}
fn transport_error(e:io::Error)->io::Error{
    use io::ErrorKind::*;
    if matches!(e.kind(),ConnectionRefused|ConnectionReset|ConnectionAborted|BrokenPipe|NotConnected|TimedOut|WouldBlock|UnexpectedEof){
        io::Error::new(e.kind(),Transient(e))
    }else{e}
}
struct Transport<S>(S);
impl<S:io::Read> io::Read for Transport<S>{
    fn read(&mut self,b:&mut [u8])->io::Result<usize>{
        if b.is_empty(){return Ok(0);}
        match self.0.read(b){
            Ok(0)=>Err(transport_error(io::Error::new(io::ErrorKind::UnexpectedEof,"peer closed connection"))),
            Ok(n)=>Ok(n),Err(e)=>Err(transport_error(e))
        }
    }
}
impl<S:io::Write> io::Write for Transport<S>{
    fn write(&mut self,b:&[u8])->io::Result<usize>{self.0.write(b).map_err(transport_error)}
    fn flush(&mut self)->io::Result<()>{self.0.flush().map_err(transport_error)}
}
fn retry<T>(max:usize,mut action:impl FnMut()->io::Result<T>,mut sleep:impl FnMut(Duration))->io::Result<(T,usize)>{
    if !(1..=5).contains(&max){return Err(crate::invalid("attempt count must be 1–5"));}
    for attempt in 1..=max{
        match action(){
            Ok(v)=>return Ok((v,attempt)),
            Err(e) if attempt<max && e.get_ref().and_then(|x|x.downcast_ref::<Transient>()).is_some()=>{
                let delay=Duration::from_secs(1u64<<(attempt-1));
                eprintln!("Transfer interrupted; retry {}/{} in {} s",attempt+1,max,delay.as_secs());
                sleep(delay);
            },
            Err(e)=>return Err(e),
        }
    }
    unreachable!()
}
#[cfg(test)]
mod retry_tests{
    use super::*;
    #[test]
    fn bounded_retry_and_fail_closed(){
        let mut calls=0;let mut delays=vec![];
        let result=retry(3,||{
            calls+=1;
            if calls<3{Err(transport_error(io::Error::from(io::ErrorKind::ConnectionReset)))}else{Ok(42)}
        },|d|delays.push(d.as_secs())).unwrap();
        assert_eq!(result,(42,3));assert_eq!(delays,vec![1,2]);
        for kind in [io::ErrorKind::InvalidData,io::ErrorKind::PermissionDenied,io::ErrorKind::UnexpectedEof]{
            let mut calls=0;
            assert!(retry::<()>(5,||{calls+=1;Err(io::Error::from(kind))},|_|panic!("unexpected retry")).is_err());
            assert_eq!(calls,1);
        }
        let mut calls=0;
        assert!(retry::<()>(2,||{calls+=1;Err(transport_error(io::Error::from(io::ErrorKind::TimedOut)))},|_|{}).is_err());
        assert_eq!(calls,2);
        assert!(retry(6,||Ok(1),|_|{}).is_err());
    }
}
