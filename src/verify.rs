//! Deterministic bounded integer arithmetic verifier. No native code execution.
use serde::Serialize;
use std::io;

#[derive(Debug,Serialize)]
pub struct ArithmeticReport{pub actual:i64,pub expected:i64,pub matches:bool}
pub use nexus_compute::evaluate;
pub fn check(expression:&str,expected:i64)->io::Result<ArithmeticReport>{
    let actual=evaluate(expression)?;
    Ok(ArithmeticReport{actual,expected,matches:actual==expected})
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn validates_and_rejects(){
        assert!(check("2 3 + 4 *",20).unwrap().matches);
        assert!(!check("2 3 +",6).unwrap().matches);
        assert!(evaluate("1 0 /").is_err());
        assert!(evaluate("9223372036854775807 1 +").is_err());
        assert!(evaluate("1 2").is_err());
    }
}
