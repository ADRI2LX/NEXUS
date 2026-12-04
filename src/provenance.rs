//! Explicit source graph. Edges are claims, not proof of truth.
use std::collections::{BTreeMap, BTreeSet};
#[derive(Default)]
pub struct Provenance {
    edges: BTreeMap<String, BTreeSet<String>>,
}
impl Provenance {
    pub fn add_source(&mut self, claim: String, source: String) {
        self.edges.entry(claim).or_default().insert(source);
    }
    pub fn ancestors(&self, claim: &str) -> BTreeSet<String> {
        let mut visited = BTreeSet::new();
        let mut pending = vec![claim.to_owned()];
        while let Some(node) = pending.pop() {
            if !visited.insert(node.clone()) { continue; }
            if let Some(sources) = self.edges.get(&node) {
                pending.extend(sources.iter().cloned());
            }
        }
        visited.remove(claim);
        visited
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn traverses_cycles_safely() {
        let mut g = Provenance::default();
        g.add_source("a".into(), "b".into());
        g.add_source("b".into(), "a".into());
        g.add_source("b".into(), "c".into());
        assert_eq!(g.ancestors("a"), BTreeSet::from(["b".into(), "c".into()]));
    }
}
