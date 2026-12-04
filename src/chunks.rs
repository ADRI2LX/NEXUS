//! Streaming chunked storage for large files in raw object stores.
use crate::{get,put,invalid,valid_id};
use serde::{Serialize,Deserialize};
use std::{io::{self,Read,Write},path::Path,fs::File};
pub const CHUNK_BYTES:usize=4*1024*1024;
pub const MAX_CHUNKS:usize=4095;
#[derive(Debug,Serialize,Deserialize)]
pub struct Manifest{
    format:String,
    pub length:u64,
    pub digest:String,
    pub chunks:Vec<String>,
}
pub fn store(root:&Path,mut input:impl Read)->io::Result<String>{
    let mut length=0u64;
    let mut hasher=blake3::Hasher::new();
    let mut chunks=Vec::new();
    loop{
        let mut bytes=Vec::new();
        (&mut input).take(CHUNK_BYTES as u64).read_to_end(&mut bytes)?;
        if bytes.is_empty(){break;}
        if chunks.len()>=MAX_CHUNKS{return Err(invalid("large file exceeds chunk limit"));}
        length+=bytes.len() as u64;
        hasher.update(&bytes);
        chunks.push(put(root,&bytes)?);
    }
    let manifest=Manifest{format:"nexus-chunks-v1".into(),length,digest:hasher.finalize().to_hex().to_string(),chunks};
    put(root,&serde_json::to_vec(&manifest).map_err(io::Error::other)?)
}
pub fn read_manifest(root:&Path,id:&str)->io::Result<Manifest>{
    let m:Manifest=serde_json::from_slice(&get(root,id)?).map_err(io::Error::other)?;
    if m.format!="nexus-chunks-v1" || m.length>MAX_CHUNKS as u64*CHUNK_BYTES as u64 || m.chunks.len()>MAX_CHUNKS ||
        m.length.div_ceil(CHUNK_BYTES as u64)!=m.chunks.len() as u64 || !valid_id(&m.digest) || m.chunks.iter().any(|id|!valid_id(id)){
        return Err(invalid("invalid chunk manifest"));
    }
    Ok(m)
}
fn stream_verified(root:&Path,id:&str,mut output:impl Write)->io::Result<()>{
    let manifest=read_manifest(root,id)?;
    let mut remaining=manifest.length;
    let mut hasher=blake3::Hasher::new();
    for chunk in manifest.chunks{
        let bytes=get(root,&chunk)?;
        let expected=remaining.min(CHUNK_BYTES as u64);
        if bytes.len() as u64!=expected{return Err(invalid("invalid chunk length"));}
        remaining-=expected;
        hasher.update(&bytes);
        output.write_all(&bytes)?;
    }
    if remaining!=0 || hasher.finalize().to_hex().as_str()!=manifest.digest{return Err(invalid("file digest mismatch"));}
    Ok(())
}
pub fn verify(root:&Path,id:&str)->io::Result<()>{stream_verified(root,id,io::sink())}
pub fn extract(root:&Path,id:&str,destination:&Path)->io::Result<()>{
    let parent=destination.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let mut temp=tempfile::NamedTempFile::new_in(parent)?;
    stream_verified(root,id,&mut temp)?;
    temp.as_file().sync_all()?;
    temp.persist_noclobber(destination).map_err(|e|e.error)?;
    Ok(())
}
pub fn store_file(root:&Path,path:&Path)->io::Result<String>{store(root,File::open(path)?)}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn roundtrip_and_tamper(){
        let tmp=tempfile::tempdir().unwrap();
        let root=tmp.path().join("objects");
        let output=tmp.path().join("output");
        let bytes=vec![5;CHUNK_BYTES+123];
        let id=store(&root,bytes.as_slice()).unwrap();
        let m=read_manifest(&root,&id).unwrap();
        assert_eq!(m.chunks.len(),2);
        extract(&root,&id,&output).unwrap();
        assert_eq!(std::fs::read(&output).unwrap(),bytes);
        assert!(extract(&root,&id,&output).is_err());
        std::fs::write(root.join(&m.chunks[1]),b"tampered").unwrap();
        let missing=tmp.path().join("failed");
        assert!(extract(&root,&id,&missing).is_err());
        assert!(!missing.exists());
    }
    #[test]
    fn empty_file(){
        let tmp=tempfile::tempdir().unwrap();
        let id=store(tmp.path(),&[][..]).unwrap();
        let out=tmp.path().join("empty");
        extract(tmp.path(),&id,&out).unwrap();
        assert_eq!(std::fs::metadata(out).unwrap().len(),0);
    }
}
