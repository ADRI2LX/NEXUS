//! Explicit public-store LAN transport. No encryption or peer authentication yet.
use crate::{get, put, list, invalid, valid_id, MAX_OBJECT_BYTES};
use std::{io::{self, Read, Write}, net::{TcpListener,TcpStream,SocketAddr}, path::Path, time::Duration, collections::BTreeSet};
const MAGIC: &[u8;8] = b"NEXUS004";
const MAX_IDS: usize = 4096;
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
    let allowed: BTreeSet<_> = ids.iter().cloned().collect();
    send(s, &serde_json::to_vec(&ids).map_err(io::Error::other)?)?;
    for _ in 0..=MAX_IDS {
        let cmd = recv(s, 64)?;
        if cmd.is_empty() { return Ok(()); }
        let id = std::str::from_utf8(&cmd).map_err(io::Error::other)?;
        if !allowed.contains(id) { return Err(invalid("unknown object")); }
        send(s, &get(root,id)?)?;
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
    for id in ids {
        if local.contains(&id) { continue; }
        send(s,id.as_bytes())?;
        let data=recv(s,MAX_OBJECT_BYTES)?;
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
