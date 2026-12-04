//! Experimental Wasm verifier: no host imports, bounded linear memory and execution fuel.
use std::io;
use wasmi::{Config,Engine,Module,Store,Linker,StoreLimits,StoreLimitsBuilder};
fn error(e:impl std::fmt::Display)->io::Error{io::Error::other(e.to_string())}
pub fn run(bytes:&[u8])->io::Result<i64>{
    if bytes.len()>256*1024{return Err(crate::invalid("module too large"));}
    let mut config=Config::default();
    config.consume_fuel(true);
    let engine=Engine::new(&config);
    let module=Module::new(&engine,bytes).map_err(error)?;
    if module.imports().next().is_some(){return Err(crate::invalid("host imports prohibited"));}
    let limits=StoreLimitsBuilder::new().memory_size(8*1024*1024).table_elements(4096).instances(1).memories(1).tables(1).build();
    let mut store=Store::new(&engine,limits);
    store.limiter(|limits|limits);
    store.set_fuel(100_000).map_err(error)?;
    let linker=Linker::<StoreLimits>::new(&engine);
    let instance=linker.instantiate_and_start(&mut store,&module).map_err(error)?;
    instance.get_typed_func::<(),i64>(&store,"verify").map_err(error)?.call(&mut store,()).map_err(error)
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn runs_and_limits(){
        assert_eq!(run(br#"(module (func (export "verify") (result i64) i64.const 42))"#).unwrap(),42);
        assert!(run(br#"(module (func (export "verify") (result i64) (loop br 0) i64.const 0))"#).is_err());
        assert!(run(br#"(module (import "host" "call" (func)) (func (export "verify") (result i64) i64.const 1))"#).is_err());
        assert!(run(br#"(module (memory 256) (func (export "verify") (result i64) i64.const 1))"#).is_err());
    }
}
