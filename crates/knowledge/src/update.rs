//! Signed release metadata, separate signature domain from knowledge.
use ed25519_dalek::{SigningKey,Signer,Signature,VerifyingKey};
use serde::{Serialize,Deserialize};
pub const MAX_MANIFEST:usize=16384;
#[derive(Serialize,Deserialize,Clone)]
#[serde(deny_unknown_fields)]
pub struct Release{pub version:String,pub platform:String,pub artifact:String,pub bytes:u64,pub blake3:String}
#[derive(Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest{pub release:Release,pub signer:[u8;32],pub signature:Vec<u8>}
#[derive(Serialize)]
pub struct Check{pub version:String,pub platform:String,pub artifact:String,pub bytes:u64,pub blake3:String,pub signer:String,pub status:&'static str,pub package_verified:bool}
fn version(s:&str)->Option<[u32;3]>{
    let parts:Vec<_>=s.split('.').collect();if parts.len()!=3{return None;}
    let mut out=[0;3];for (i,p) in parts.iter().enumerate(){if p.is_empty()||p.len()>9||p.len()>1&&p.starts_with('0')||!p.bytes().all(|b|b.is_ascii_digit()){return None;}out[i]=p.parse().ok()?;}Some(out)
}
fn valid(r:&Release)->bool{
    version(&r.version).is_some()&&matches!(r.platform.as_str(),"android"|"ios"|"windows"|"linux"|"macos"|"web")&&
    !r.artifact.is_empty()&&r.artifact.len()<=120&&r.artifact!="."&&r.artifact!=".."&&r.artifact.bytes().all(|b|b.is_ascii_alphanumeric()||b"-_.".contains(&b))&&
    (1..=2*1024*1024*1024).contains(&r.bytes)&&super::valid_id(&r.blake3)
}
fn payload(r:&Release)->Vec<u8>{let mut p=b"NEXUS-RELEASE-v1\0".to_vec();p.extend(serde_json::to_vec(r).expect("release"));p}
impl Manifest{
    pub fn sign(release:Release,key:&SigningKey)->Option<Self>{
        if !valid(&release){return None;}
        let signature=key.sign(&payload(&release)).to_bytes().to_vec();
        Some(Self{release,signer:key.verifying_key().to_bytes(),signature})
    }
}
pub fn check(input:&[u8],expected:&str,current:&str,platform:&str)->Option<Check>{
    if input.len()>MAX_MANIFEST||!super::valid_id(expected){return None;}
    let m:Manifest=serde_json::from_slice(input).ok()?;
    let signer=blake3::hash(&m.signer).to_hex().to_string();
    if signer!=expected||!valid(&m.release)||m.release.platform!=platform{return None;}
    VerifyingKey::from_bytes(&m.signer).ok()?.verify_strict(&payload(&m.release),&Signature::from_slice(&m.signature).ok()?).ok()?;
    let r=m.release;
    let status=match version(&r.version)?.cmp(&version(current)?){std::cmp::Ordering::Greater=>"update_available",std::cmp::Ordering::Equal=>"current",std::cmp::Ordering::Less=>"older_version_rejected"};
    Some(Check{version:r.version,platform:r.platform,artifact:r.artifact,bytes:r.bytes,blake3:r.blake3,signer,status,package_verified:false})
}
/// Verify a newer signed package using bounded streaming, without installing it.
pub fn verify_file(input:&[u8],expected:&str,current:&str,platform:&str,path:&std::path::Path)->Option<Check>{
    use std::io::Read;
    let mut c=check(input,expected,current,platform)?;
    if c.status!="update_available"||path.file_name()?.to_str()?!=c.artifact{return None;}
    let metadata=std::fs::symlink_metadata(path).ok()?;
    if !metadata.is_file()||metadata.len()!=c.bytes{return None;}
    let mut file=std::fs::File::open(path).ok()?;
    let mut hasher=blake3::Hasher::new();let mut total=0u64;let mut buf=[0;65536];
    loop{let n=file.read(&mut buf).ok()?;if n==0{break;}total+=n as u64;if total>c.bytes{return None;}hasher.update(&buf[..n]);}
    if total!=c.bytes||hasher.finalize().to_hex().as_str()!=c.blake3{return None;}
    c.package_verified=true;Some(c)
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn rejects_wrong_signer_platform_tampering_and_downgrade(){
        let key=SigningKey::from_bytes(&[9;32]);let pin=blake3::hash(&key.verifying_key().to_bytes()).to_hex().to_string();
        let mut m=Manifest::sign(Release{version:"0.77.0".into(),platform:"android".into(),artifact:"nexus.apk".into(),bytes:3,blake3:blake3::hash(b"apk").to_hex().to_string()},&key).unwrap();
        let data=serde_json::to_vec(&m).unwrap();
        assert_eq!(check(&data,&pin,"0.76.0","android").unwrap().status,"update_available");
        assert_eq!(check(&data,&pin,"0.77.0","android").unwrap().status,"current");
        assert_eq!(check(&data,&pin,"0.78.0","android").unwrap().status,"older_version_rejected");
        assert!(check(&data,&pin,"0.76.0","ios").is_none());
        assert!(check(&data,&"a".repeat(64),"0.76.0","android").is_none());
        let t=tempfile::tempdir().unwrap();let file=t.path().join("nexus.apk");
        std::fs::write(&file,b"apk").unwrap();
        assert!(verify_file(&data,&pin,"0.76.0","android",&file).unwrap().package_verified);
        std::fs::write(&file,b"bad").unwrap();assert!(verify_file(&data,&pin,"0.76.0","android",&file).is_none());
        assert!(verify_file(&data,&pin,"0.77.0","android",&file).is_none());
        m.release.bytes+=1;assert!(check(&serde_json::to_vec(&m).unwrap(),&pin,"0.76.0","android").is_none());
    }
}
