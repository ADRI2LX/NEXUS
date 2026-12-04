//! Persistent signed revisions, with validated parent references.
use crate::{get, put, list, invalid, knowledge::SignedRevision};
use std::{io, path::PathBuf, collections::BTreeSet};

pub struct History {
    pub objects: PathBuf,
    pub revisions: PathBuf,
}
impl History {
    /// Import verified revisions in parent-first order. Partial progress is retained on error.
    pub fn import(&self, source: &History) -> io::Result<usize> {
        std::fs::create_dir_all(&self.objects)?;
        std::fs::create_dir_all(&self.revisions)?;
        let existing: BTreeSet<_> = list(&self.revisions)?.into_iter().collect();
        let mut pending = std::collections::BTreeMap::new();
        for id in list(&source.revisions)? {
            let r = source.read(&id)?;
            if existing.contains(&id) { let local=self.read(&id)?; get(&self.objects,&local.revision.object)?; continue; }
            pending.insert(id,r);
        }
        let mut known=existing;
        let mut count=0;
        while !pending.is_empty() {
            let ready:Vec<_>=pending.iter().filter(|(_,r)|r.revision.parents.iter().all(|p|known.contains(p))).map(|(id,_)|id.clone()).collect();
            if ready.is_empty(){return Err(invalid("missing parent or cyclic history"));}
            for id in ready {
                let r=pending.remove(&id).expect("known pending revision");
                let bytes=get(&source.objects,&r.revision.object)?;
                put(&self.objects,&bytes)?;
                self.append(&r)?;
                known.insert(id);
                count+=1;
            }
        }
        Ok(count)
    }
    pub fn append(&self, r: &SignedRevision) -> io::Result<String> {
        if !r.verify() { return Err(invalid("invalid revision signature")); }
        get(&self.objects, &r.revision.object)?;
        for parent in &r.revision.parents { self.read(parent)?; }
        let bytes = serde_json::to_vec(r).map_err(io::Error::other)?;
        put(&self.revisions, &bytes)
    }
    pub fn read(&self, id: &str) -> io::Result<SignedRevision> {
        let r: SignedRevision = serde_json::from_slice(&get(&self.revisions, id)?).map_err(io::Error::other)?;
        if !r.verify() || r.id() != id { return Err(invalid("invalid revision")); }
        Ok(r)
    }
    pub fn ancestors(&self, id: &str) -> io::Result<BTreeSet<String>> {
        let mut seen = BTreeSet::new();
        let mut pending = self.read(id)?.revision.parents;
        while let Some(parent) = pending.pop() {
            if seen.insert(parent.clone()) { pending.extend(self.read(&parent)?.revision.parents); }
        }
        Ok(seen)
    }
    pub fn heads(&self) -> io::Result<BTreeSet<String>> {
        let mut heads: BTreeSet<_> = list(&self.revisions)?.into_iter().collect();
        for id in heads.clone() {
            for parent in self.read(&id)?.revision.parents {
                self.read(&parent)?;
                heads.remove(&parent);
            }
        }
        Ok(heads)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::knowledge::Revision;
    use ed25519_dalek::SigningKey;
    #[test]
    fn persistent_history_and_merge() {
        let tmp = tempfile::tempdir().unwrap();
        let h = History { objects: tmp.path().join("objects"), revisions: tmp.path().join("revisions") };
        let obj = put(&h.objects, b"lesson").unwrap();
        let key = SigningKey::from_bytes(&[3;32]);
        let make = |title: &str, parents: Vec<String>| SignedRevision::sign(Revision { title: title.into(), object: obj.clone(), parents, sources: vec![] }, &key);
        let root = h.append(&make("root", vec![])).unwrap();
        let a = h.append(&make("a", vec![root.clone()])).unwrap();
        let b = h.append(&make("b", vec![root.clone()])).unwrap();
        assert_eq!(h.heads().unwrap(), BTreeSet::from([a.clone(), b.clone()]));
        let merge = h.append(&make("merge", vec![a.clone(), b.clone()])).unwrap();
        assert_eq!(h.ancestors(&merge).unwrap(), BTreeSet::from([root,a,b]));
        assert_eq!(h.heads().unwrap(), BTreeSet::from([merge]));
        assert!(h.append(&make("orphan", vec!["0".repeat(64)])).is_err());
    }
}
