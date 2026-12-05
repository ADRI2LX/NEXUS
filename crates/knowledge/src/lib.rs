//! Signed, immutable knowledge revisions.
pub mod update;
pub mod store;
pub mod bundle;
pub mod transfer;
pub mod backup;
pub mod author;
pub mod learning;
use ed25519_dalek::{SigningKey, VerifyingKey, Signature, Signer};
use serde::{Serialize, Deserialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Revision {
    pub title: String,
    pub object: String,
    pub parents: Vec<String>,
    pub sources: Vec<String>,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SignedRevision {
    pub revision: Revision,
    pub author: [u8; 32],
    pub signature: Vec<u8>,
}
fn payload(r: &Revision) -> Vec<u8> {
    let mut bytes = b"NEXUS-REVISION-v1\0".to_vec();
    bytes.extend(serde_json::to_vec(r).expect("serializable revision"));
    bytes
}
impl SignedRevision {
    pub fn sign(revision: Revision, key: &SigningKey) -> Self {
        let signature = key.sign(&payload(&revision)).to_bytes().to_vec();
        Self { revision, author: key.verifying_key().to_bytes(), signature }
    }
    pub fn verify(&self) -> bool {
        let Ok(key) = VerifyingKey::from_bytes(&self.author) else { return false };
        let Ok(sig) = Signature::from_slice(&self.signature) else { return false };
        key.verify_strict(&payload(&self.revision), &sig).is_ok()
    }
    pub fn id(&self) -> String {
        blake3::hash(&serde_json::to_vec(self).expect("serializable envelope")).to_hex().to_string()
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn detects_modified_revision() {
        let key = SigningKey::from_bytes(&[42; 32]);
        let mut signed = SignedRevision::sign(Revision { title: "Lesson".into(), object: "abc".into(), parents: vec![], sources: vec![] }, &key);
        assert!(signed.verify());
        signed.revision.title = "Altered".into();
        assert!(!signed.verify());
    }
}

pub const MAX_CAPSULE:usize=512*1024;
#[derive(Serialize,Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Capsule{
    pub format:String,
    pub id:String,
    pub signed:SignedRevision,
    pub text:String,
}
fn valid_id(s:&str)->bool{s.len()==64&&s.bytes().all(|b|b.is_ascii_digit()||(b'a'..=b'f').contains(&b))}
impl Capsule{
    pub fn verify(&self)->bool{
        let r=&self.signed.revision;
        self.format=="nexus-text-capsule-v1"&&valid_id(&self.id)&&self.signed.verify()&&self.signed.id()==self.id&&
        self.text.len()<=128*1024&&!self.text.contains('\0')&&r.title.len()<=800&&
        r.parents.len()<=128&&r.parents.iter().all(|p|valid_id(p))&&r.sources.len()<=128&&
        !r.sources.iter().any(|s|s.len()>4096||s.starts_with("urn:nexus:")&&s!="urn:nexus:mobile-draft-import-v1")&&
        blake3::hash(self.text.as_bytes()).to_hex().as_str()==r.object
    }
}
#[derive(Serialize)]
pub struct CapsuleView{
    pub id:String,pub title:String,pub text:String,pub author:String,pub parents:Vec<String>,pub sources:Vec<String>,pub signature_verified:bool,pub ancestry_verified:bool
}
pub fn inspect_capsule(input:&[u8])->Option<CapsuleView>{
    if input.len()>MAX_CAPSULE{return None;}
    let c:Capsule=serde_json::from_slice(input).ok()?;
    if !c.verify(){return None;}
    Some(CapsuleView{id:c.id,title:c.signed.revision.title,text:c.text,author:blake3::hash(&c.signed.author).to_hex().to_string(),parents:c.signed.revision.parents,sources:c.signed.revision.sources,signature_verified:true,ancestry_verified:false})
}
#[cfg(test)]
mod capsule_tests{
    use super::*;
    #[test]
    fn exact_original_format_and_tamper(){
        let text="Éducation\nMaji".to_owned();
        let signed=SignedRevision::sign(Revision{title:"Lesson".into(),object:blake3::hash(text.as_bytes()).to_hex().to_string(),parents:vec!["a".repeat(64)],sources:vec![]},&SigningKey::from_bytes(&[7;32]));
        let mut c=Capsule{format:"nexus-text-capsule-v1".into(),id:signed.id(),signed,text};
        let v=inspect_capsule(&serde_json::to_vec(&c).unwrap()).unwrap();
        assert!(v.signature_verified&&!v.ancestry_verified);
        c.text.push('!');assert!(!c.verify());c.text.pop();
        c.signed.revision.title.push('!');assert!(!c.verify());
    }
}
