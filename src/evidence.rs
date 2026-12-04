//! Offline evidence report. Source assertions are not independently verified.
use crate::{history::History,identity::fingerprint,trust::{TrustStore,Status},get};
use serde::Serialize;
use std::{collections::BTreeSet,io};
#[derive(Serialize)]
pub struct Report{
    pub revision_id:String,
    pub author_fingerprint:String,
    pub signature_valid:bool,
    pub object_integrity_valid:bool,
    pub author_status:Status,
    pub ancestor_count:usize,
    pub declared_sources:BTreeSet<String>,
    pub verdict:&'static str,
}
pub fn assess(h:&History,id:&str,trust:&TrustStore)->io::Result<Report>{
    let r=h.read(id)?;
    get(&h.objects,&r.revision.object)?;
    let ancestors=h.ancestors(id)?;
    let mut sources:BTreeSet<_>=r.revision.sources.iter().cloned().collect();
    for ancestor in &ancestors{
        let previous=h.read(ancestor)?;
        get(&h.objects,&previous.revision.object)?;
        sources.extend(previous.revision.sources);
    }
    Ok(Report{
        revision_id:id.into(),author_fingerprint:fingerprint(&r.author),
        signature_valid:true,object_integrity_valid:true,author_status:trust.status(&r.author),
        ancestor_count:ancestors.len(),declared_sources:sources,verdict:"unverified factual claims"
    })
}
