//! Shared bounded object transfer protocol for public TCP and mutually authenticated TLS.
use crate::{get, put, list, invalid, valid_id, MAX_OBJECT_BYTES};
use std::{io::{self, Read, Write}, net::{TcpListener,TcpStream,SocketAddr}, path::Path, time::Duration, collections::BTreeSet};
const MAGIC: &[u8;8] = b"NEXUS004";
const MAX_IDS: usize = 4096;
const SESSION_BYTES: u64 = 2 * 1024 * 1024 * 1024;
fn debit(remaining: &mut u64, size: usize) -> io::Result<()> {
    *remaining=remaining.checked_sub(size as u64).ok_or_else(||invalid("session byte budget exceeded; retry to resume"))?;
    Ok(())
}
pub(crate) fn configure(s: &TcpStream) -> io::Result<()> {
    s.set_read_timeout(Some(Duration::from_secs(10)))?;
    s.set_write_timeout(Some(Duration::from_secs(10)))
}
fn send(s: &mut impl Write, data: &[u8]) -> io::Result<()> {
    if data.len() > MAX_OBJECT_BYTES { return Err(invalid("frame too large")); }
    s.write_all(&(data.len() as u32).to_be_bytes())?;
    s.write_all(data)?;
    s.flush()
}
fn recv(s: &mut impl Read, limit: usize) -> io::Result<Vec<u8>> {
    let mut n = [0u8;4];
    s.read_exact(&mut n)?;
    let n = u32::from_be_bytes(n) as usize;
    if n > limit { return Err(invalid("frame too large")); }
    let mut bytes = vec![0; n];
    s.read_exact(&mut bytes)?;
    Ok(bytes)
}
pub fn serve_session(mut s: TcpStream, root: &Path) -> io::Result<()> {
    configure(&s)?;
    serve_protocol(&mut s, root)
}
pub(crate) fn serve_protocol<S:Read+Write>(s:&mut S,root:&Path)->io::Result<()> {
    let mut magic = [0;8];
    s.read_exact(&mut magic)?;
    if &magic != MAGIC { return Err(invalid("unknown protocol")); }
    let ids = list(root)?;
    if ids.len() > MAX_IDS { return Err(invalid("inventory too large")); }
    let mut allowed: BTreeSet<_> = ids.iter().cloned().collect();
    let mut remaining=SESSION_BYTES;
    send(s, &serde_json::to_vec(&ids).map_err(io::Error::other)?)?;
    for _ in 0..=MAX_IDS {
        let cmd = recv(s, 64)?;
        if cmd.is_empty() { return Ok(()); }
        let id = std::str::from_utf8(&cmd).map_err(io::Error::other)?;
        if !allowed.remove(id) { return Err(invalid("unknown or repeated object request")); }
        let data=get(root,id)?;
        debit(&mut remaining,data.len())?;
        send(s,&data)?;
    }
    Err(invalid("request limit"))
}
pub fn serve(listener: TcpListener, root: &Path) -> io::Result<()> {
    for s in listener.incoming() {
        if let Err(e) = serve_session(s?,root) { eprintln!("session rejected: {e}"); }
    }
    Ok(())
}
pub fn pull(addr: SocketAddr, root: &Path) -> io::Result<usize> {
    let mut s = TcpStream::connect_timeout(&addr, Duration::from_secs(10))?;
    configure(&s)?;
    pull_protocol(&mut s,root)
}
#[derive(Default,serde::Serialize)]
pub struct TransferStats{
    pub downloaded:usize,
    pub reused:usize,
    pub downloaded_bytes:u64,
    pub reused_bytes:u64,
    pub resumed:usize,
    pub resumed_bytes:u64,
}
/// Reuse only locally verified objects announced by this peer. The staging
/// directory may retain a previous partial transfer of the same selection.
/// Reject any unexpected cached entries before accepting new data.
pub(crate) fn pull_reusing<S:Read+Write>(s:&mut S,stage:&Path,local:&Path)->io::Result<TransferStats>{
    std::fs::create_dir_all(stage)?;
    s.write_all(MAGIC)?;s.flush()?;
    let ids:Vec<String>=serde_json::from_slice(&recv(s,MAX_IDS*68+2)?).map_err(io::Error::other)?;
    let unique:BTreeSet<_>=ids.iter().collect();
    if ids.len()>MAX_IDS||unique.len()!=ids.len()||ids.iter().any(|id|!valid_id(id)){return Err(invalid("invalid inventory"));}
    for entry in std::fs::read_dir(stage)?{
        let entry=entry?;
        let name=entry.file_name().into_string().map_err(|_|invalid("invalid cache filename"))?;
        if !unique.contains(&name)||!entry.file_type()?.is_file(){return Err(invalid("cache contains unexpected entries; use a new cache"));}
    }
    let mut stats=TransferStats::default();
    let mut remaining=SESSION_BYTES;
    for id in ids{
        if std::fs::symlink_metadata(stage.join(&id)).is_ok(){
            let data=get(stage,&id)?;
            debit(&mut remaining,data.len())?;
            stats.resumed+=1;stats.resumed_bytes+=data.len() as u64;
            continue;
        }
        let (data,reused)=match std::fs::symlink_metadata(local.join(&id)){
            Ok(_)=>(get(local,&id)?,true),
            Err(e) if e.kind()==io::ErrorKind::NotFound=>{
                send(s,id.as_bytes())?;
                let data=recv(s,MAX_OBJECT_BYTES.min(remaining as usize))?;
                if blake3::hash(&data).to_hex().as_str()!=id{return Err(invalid("peer sent corrupt object"));}
                (data,false)
            },
            Err(e)=>return Err(e),
        };
        debit(&mut remaining,data.len())?;
        put(stage,&data)?;
        if reused{stats.reused+=1;stats.reused_bytes+=data.len() as u64;}
        else{stats.downloaded+=1;stats.downloaded_bytes+=data.len() as u64;}
    }
    send(s,&[])?;
    Ok(stats)
}
pub(crate) fn pull_protocol<S:Read+Write>(s:&mut S,root:&Path)->io::Result<usize>{
    std::fs::create_dir_all(root)?;
    let local: BTreeSet<_> = list(root)?.into_iter().collect();
    s.write_all(MAGIC)?;
    s.flush()?;
    let ids: Vec<String> = serde_json::from_slice(&recv(s, MAX_IDS*68+2)?).map_err(io::Error::other)?;
    let unique: BTreeSet<_> = ids.iter().collect();
    if ids.len()>MAX_IDS || unique.len()!=ids.len() || ids.iter().any(|id| !valid_id(id)) {
        return Err(invalid("invalid inventory"));
    }
    let mut count=0;
    let mut remaining=SESSION_BYTES;
    for id in ids {
        if local.contains(&id) { continue; }
        send(s,id.as_bytes())?;
        let data=recv(s,MAX_OBJECT_BYTES.min(remaining as usize))?;
        debit(&mut remaining,data.len())?;
        if blake3::hash(&data).to_hex().as_str()!=id { return Err(invalid("peer sent corrupt object")); }
        put(root,&data)?;
        count+=1;
    }
    send(s,&[])?;
    Ok(count)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn budget_is_bounded(){
        let mut remaining=10;
        debit(&mut remaining,8).unwrap();
        assert_eq!(remaining,2);
        assert!(debit(&mut remaining,3).is_err());
        assert_eq!(remaining,2);
    }
    #[test]
    fn repeated_requests_rejected(){
        let t=tempfile::tempdir().unwrap();
        let root=t.path().join("objects");
        let id=put(&root,b"sample").unwrap();
        let listener=TcpListener::bind("127.0.0.1:0").unwrap();
        let addr=listener.local_addr().unwrap();
        let worker=std::thread::spawn(move||{
            let result=serve_session(listener.accept().unwrap().0,&root);
            assert!(result.is_err());
        });
        let mut client=TcpStream::connect(addr).unwrap();
        configure(&client).unwrap();
        client.write_all(MAGIC).unwrap();
        recv(&mut client,1024).unwrap();
        send(&mut client,id.as_bytes()).unwrap();
        assert_eq!(recv(&mut client,1024).unwrap(),b"sample");
        send(&mut client,id.as_bytes()).unwrap();
        assert!(recv(&mut client,1024).is_err());
        worker.join().unwrap();
    }
    #[test]
    fn selection_reuses_only_announced_objects(){
        let t=tempfile::tempdir().unwrap();
        let src=t.path().join("source");let local=t.path().join("local");let stage=t.path().join("stage");
        let shared=put(&src,b"shared").unwrap();
        let fresh=put(&src,b"new").unwrap();
        put(&local,b"shared").unwrap();
        let private=put(&local,b"private").unwrap();
        let listener=TcpListener::bind("127.0.0.1:0").unwrap();let addr=listener.local_addr().unwrap();
        let worker=std::thread::spawn(move||serve_session(listener.accept().unwrap().0,&src).unwrap());
        let mut socket=TcpStream::connect(addr).unwrap();configure(&socket).unwrap();
        let stats=pull_reusing(&mut socket,&stage,&local).unwrap();
        worker.join().unwrap();
        assert_eq!(stats.downloaded,1);assert_eq!(stats.reused,1);
        assert_eq!(stats.downloaded_bytes,3);assert_eq!(stats.reused_bytes,6);
        assert_eq!(get(&stage,&shared).unwrap(),b"shared");assert_eq!(get(&stage,&fresh).unwrap(),b"new");
        assert!(!stage.join(private).exists());
    }
    #[test]
    fn interruption_resume_and_cache_rejection(){
        let t=tempfile::tempdir().unwrap();
        let src=t.path().join("source");let local=t.path().join("local");let stage=t.path().join("stage");
        put(&src,b"first payload").unwrap();put(&src,b"second payload").unwrap();
        let ids=list(&src).unwrap();let first=ids[0].clone();
        let listener=TcpListener::bind("127.0.0.1:0").unwrap();let addr=listener.local_addr().unwrap();
        let source=src.clone();
        let worker=std::thread::spawn(move||{
            let (mut s,_)=listener.accept().unwrap();configure(&s).unwrap();
            let mut magic=[0;8];s.read_exact(&mut magic).unwrap();assert_eq!(&magic,MAGIC);
            let ids=list(&source).unwrap();send(&mut s,&serde_json::to_vec(&ids).unwrap()).unwrap();
            let id=recv(&mut s,64).unwrap();assert_eq!(id,ids[0].as_bytes());
            send(&mut s,&get(&source,&ids[0]).unwrap()).unwrap();
            let id=recv(&mut s,64).unwrap();assert_eq!(id,ids[1].as_bytes());
            // Truncated second frame: only the completed first object can survive.
            s.write_all(&100u32.to_be_bytes()).unwrap();s.write_all(b"partial").unwrap();drop(s);
            serve_session(listener.accept().unwrap().0,&source).unwrap();
            assert!(serve_session(listener.accept().unwrap().0,&source).is_err());
        });
        let mut socket=TcpStream::connect(addr).unwrap();configure(&socket).unwrap();
        assert!(pull_reusing(&mut socket,&stage,&local).is_err());drop(socket);
        assert_eq!(list(&stage).unwrap(),vec![first.clone()]);assert!(!local.exists());
        let mut socket=TcpStream::connect(addr).unwrap();configure(&socket).unwrap();
        let stats=pull_reusing(&mut socket,&stage,&local).unwrap();drop(socket);
        assert_eq!(stats.resumed,1);assert_eq!(stats.downloaded,1);assert_eq!(list(&stage).unwrap(),ids);
        put(&stage,b"unrelated").unwrap();
        let mut socket=TcpStream::connect(addr).unwrap();configure(&socket).unwrap();
        assert!(pull_reusing(&mut socket,&stage,&local).is_err());drop(socket);
        worker.join().unwrap();
    }
    #[test]
    fn loopback_incremental() {
        let t=tempfile::tempdir().unwrap();
        let src=t.path().join("src");
        let dst=t.path().join("dst");
        let id=put(&src,b"local knowledge").unwrap();
        let listener=TcpListener::bind("127.0.0.1:0").unwrap();
        let addr=listener.local_addr().unwrap();
        let worker=std::thread::spawn(move || {
            for _ in 0..2 { serve_session(listener.accept().unwrap().0,&src).unwrap(); }
        });
        assert_eq!(pull(addr,&dst).unwrap(),1);
        assert_eq!(pull(addr,&dst).unwrap(),0);
        assert_eq!(get(&dst,&id).unwrap(),b"local knowledge");
        worker.join().unwrap();
    }
}
