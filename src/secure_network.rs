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
