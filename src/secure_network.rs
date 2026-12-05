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
            let socket=socket?;configure(&socket)?;
            let conn=ServerConnection::new(config.clone()).map_err(error)?;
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
    use std::io::{Read,Write};
    for p in [&stage.objects,&stage.revisions,&dest.objects,&dest.revisions]{
        std::fs::create_dir_all(p)?;
        if !std::fs::symlink_metadata(p)?.is_dir(){return Err(crate::invalid("store must be a real directory"));}
    }
    let paths=[&stage.objects,&stage.revisions,&dest.objects,&dest.revisions].iter().map(std::fs::canonicalize).collect::<Result<Vec<_>,_>>()?;
    for i in 0..paths.len(){for j in i+1..paths.len(){if paths[i].starts_with(&paths[j])||paths[j].starts_with(&paths[i]){return Err(crate::invalid("overlapping cache or library stores"));}}}
    let config=Arc::new(ClientConfig::builder().with_root_certificates(roots(ca)?).with_client_auth_cert(certs(cert)?,key(private_key)?).map_err(error)?);
    let name=ServerName::try_from(name.to_owned()).map_err(error)?;
    let socket=TcpStream::connect_timeout(&addr,Duration::from_secs(10))?;configure(&socket)?;
    let conn=ClientConnection::new(config,name).map_err(error)?;
    let mut stream=StreamOwned::new(conn,socket);
    stream.write_all(LIBRARY_MAGIC)?;stream.flush()?;
    let mut magic=[0;8];stream.read_exact(&mut magic)?;
    if &magic!=LIBRARY_MAGIC{return Err(crate::invalid("unknown library protocol"));}
    let objects=crate::network::pull_reusing(&mut stream,&stage.objects,&dest.objects)?;
    let revisions=crate::network::pull_reusing(&mut stream,&stage.revisions,&dest.revisions)?;
    let audit=crate::audit::inspect(stage)?;
    if !audit.issues.is_empty()||audit.orphan_objects!=0||audit.revisions==0{return Err(crate::invalid("received library failed audit"));}
    Ok(SelectionReport{imported:dest.import(stage)?,objects,revisions})
}
