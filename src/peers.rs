//! Local, explicit device approval. Separate from document author trust.
use crate::{invalid,valid_id};
use rusqlite::{Connection,OpenFlags,OptionalExtension,params};
use serde::Serialize;
use std::{io,fs,path::Path,net::{SocketAddrV4,Ipv4Addr},time::Duration};
const MAX_PEERS:i64=256;
fn db_error(e:rusqlite::Error)->io::Error{io::Error::other(e)}
#[derive(Debug,Serialize)]
pub struct Peer {
    pub identity:String,
    pub certificate:String,
    pub label:String,
    pub hostname:String,
    pub revoked:bool,
}
fn validate(identity:&str,certificate:&str,label:&str,hostname:&str)->io::Result<()>{
    if !valid_id(identity)||!valid_id(certificate)||label.trim().is_empty()||label.len()>120||label.chars().any(char::is_control)||hostname.len()>253||hostname.is_empty()||!hostname.bytes().all(|b|b.is_ascii_alphanumeric()||b==b'.'||b==b'-'){
        return Err(invalid("invalid peer identity, certificate, label or hostname"));
    }
    rustls::pki_types::ServerName::try_from(hostname.to_owned()).map_err(|_|invalid("invalid TLS hostname"))?;
    Ok(())
}
pub fn endpoint(value:&str)->io::Result<SocketAddrV4>{
    let addr:SocketAddrV4=value.parse().map_err(|_|invalid("expected private IPv4 endpoint"))?;
    let ip:Ipv4Addr=*addr.ip();
    if addr.port()==0||!(ip.is_private()||ip.is_loopback()||ip.is_link_local()){return Err(invalid("expected private IPv4 endpoint"));}
    Ok(addr)
}
pub fn ensure_outside(path:&Path,roots:&[&Path])->io::Result<()>{
    let parent=path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let resolved=fs::canonicalize(parent)?.join(path.file_name().ok_or_else(||invalid("invalid registry path"))?);
    for root in roots{
        if resolved.starts_with(fs::canonicalize(root)?){return Err(invalid("peer registry must be outside shared library and cache"));}
    }
    Ok(())
}
fn open(path:&Path,write:bool)->io::Result<Connection>{
    if write{
        let mut options=fs::OpenOptions::new();options.write(true).create_new(true);
        #[cfg(unix)]
        {use std::os::unix::fs::OpenOptionsExt;options.mode(0o600);}
        match options.open(path){
            Ok(_)=>{},
            Err(e) if e.kind()==io::ErrorKind::AlreadyExists=>{},
            Err(e)=>return Err(e)
        }
    }
    if !fs::symlink_metadata(path)?.is_file(){return Err(invalid("registry must be a regular file"));}
    let flags=if write{OpenFlags::SQLITE_OPEN_READ_WRITE}else{OpenFlags::SQLITE_OPEN_READ_ONLY};
    let conn=Connection::open_with_flags(path,flags).map_err(db_error)?;
    conn.busy_timeout(Duration::from_secs(5)).map_err(db_error)?;
    if write{
        conn.execute_batch("CREATE TABLE IF NOT EXISTS peers(identity TEXT PRIMARY KEY,certificate TEXT NOT NULL UNIQUE,label TEXT NOT NULL,hostname TEXT NOT NULL,revoked INTEGER NOT NULL CHECK(revoked IN(0,1)));").map_err(db_error)?;
    }
    Ok(conn)
}
fn row(r:&rusqlite::Row<'_>)->rusqlite::Result<Peer>{
    Ok(Peer{identity:r.get(0)?,certificate:r.get(1)?,label:r.get(2)?,hostname:r.get(3)?,revoked:r.get(4)?})
}
pub fn approve(path:&Path,identity:&str,certificate:&str,label:&str,hostname:&str)->io::Result<()>{
    validate(identity,certificate,label,hostname)?;
    let mut conn=open(path,true)?;
    let tx=conn.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate).map_err(db_error)?;
    let count:i64=tx.query_row("SELECT count(*) FROM peers",[],|r|r.get(0)).map_err(db_error)?;
    if count>=MAX_PEERS{return Err(invalid("peer registry full"));}
    // No silent re-approval, replacement or resurrection of revoked records.
    tx.execute("INSERT INTO peers VALUES(?1,?2,?3,?4,0)",params![identity,certificate,label,hostname]).map_err(db_error)?;
    tx.commit().map_err(db_error)
}
pub fn revoke(path:&Path,identity:&str)->io::Result<()>{
    if !valid_id(identity){return Err(invalid("invalid identity"));}
    let conn=open(path,false)?;
    drop(conn);
    let conn=open(path,true)?;
    if conn.execute("UPDATE peers SET revoked=1 WHERE identity=?1",[identity]).map_err(db_error)?!=1{return Err(invalid("unknown peer"));}
    Ok(())
}
pub fn list(path:&Path)->io::Result<Vec<Peer>>{
    let conn=open(path,false)?;
    let mut stmt=conn.prepare("SELECT identity,certificate,label,hostname,revoked FROM peers ORDER BY label,identity LIMIT 257").map_err(db_error)?;
    let rows=stmt.query_map([],row).map_err(db_error)?.collect::<Result<Vec<_>,_>>().map_err(db_error)?;
    if rows.len()>MAX_PEERS as usize{return Err(invalid("oversized peer registry"));}
    for p in &rows{validate(&p.identity,&p.certificate,&p.label,&p.hostname)?;}
    Ok(rows)
}
pub fn approved(path:&Path,identity:&str)->io::Result<Peer>{
    if !valid_id(identity){return Err(invalid("invalid identity"));}
    let conn=open(path,false)?;
    let p=conn.query_row("SELECT identity,certificate,label,hostname,revoked FROM peers WHERE identity=?1",[identity],row).optional().map_err(db_error)?.ok_or_else(||invalid("unknown peer"))?;
    validate(&p.identity,&p.certificate,&p.label,&p.hostname)?;
    if p.revoked{return Err(invalid("peer revoked"));}
    Ok(p)
}
pub fn certificate_allowed(path:&Path,certificate:&str)->io::Result<bool>{
    if !valid_id(certificate){return Err(invalid("invalid certificate fingerprint"));}
    Ok(list(path)?.iter().any(|p|!p.revoked&&p.certificate==certificate))
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn persistent_approval_and_revocation(){
        let t=tempfile::tempdir().unwrap();let path=t.path().join("peers.db");
        let id="a".repeat(64);let pin="b".repeat(64);
        assert!(approved(&path,&id).is_err());
        approve(&path,&id,&pin,"Research PC","localhost").unwrap();
        assert_eq!(approved(&path,&id).unwrap().certificate,pin);
        assert!(certificate_allowed(&path,&pin).unwrap());
        assert!(approve(&path,&id,&"c".repeat(64),"Replacement","localhost").is_err());
        assert!(approve(&path,&"d".repeat(64),&pin,"Duplicate","localhost").is_err());
        revoke(&path,&id).unwrap();
        assert!(approved(&path,&id).is_err());assert!(!certificate_allowed(&path,&pin).unwrap());
        assert!(list(&path).unwrap()[0].revoked);
        assert!(approve(&path,&id,&pin,"Reapprove","localhost").is_err());
        assert!(endpoint("8.8.8.8:7878").is_err());assert!(endpoint("127.0.0.1:7878").is_ok());
        let lib=t.path().join("library");fs::create_dir(&lib).unwrap();
        assert!(ensure_outside(&lib.join("peers.db"),&[&lib]).is_err());
    }
}
