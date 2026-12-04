//! Signed, immutable knowledge revisions.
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
