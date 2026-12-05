//! Narrow C/JNI boundary around the shared calculation kernel.
use nexus_compute::{evaluate,MAX_EXPRESSION_BYTES};
/// 0 = success, 1 = invalid expression, 2 = invalid argument or bridge error.
/// # Safety
/// input must point to len initialized readable bytes; output must be aligned,
/// writable and not overlap the input. Callers must guarantee these conditions.
#[no_mangle]
pub unsafe extern "C" fn nexus_compute_evaluate(input:*const u8,len:usize,output:*mut i64)->i32{
    if input.is_null()||output.is_null()||len==0||len>MAX_EXPRESSION_BYTES{return 2;}
    let result=std::panic::catch_unwind(||{
        let bytes=unsafe{std::slice::from_raw_parts(input,len)};
        std::str::from_utf8(bytes).ok().and_then(|s|evaluate(s).ok())
    });
    match result{Ok(Some(v))=>{unsafe{output.write(v)};0},Ok(None)=>1,Err(_)=>2}
}
#[cfg(target_os="android")]
mod android{
    use super::*;
    use jni::{JNIEnv,objects::{JClass,JByteArray},sys::jlongArray};
    #[no_mangle]
    pub extern "system" fn Java_org_nexus_local_NativeCompute_evaluateNative(env:JNIEnv,_class:JClass,bytes:JByteArray)->jlongArray{
        let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||{
            let len=env.get_array_length(&bytes).ok()? as usize;
            if len==0||len>MAX_EXPRESSION_BYTES{return Some([2,0]);}
            let data=env.convert_byte_array(&bytes).ok()?;
            let mut value=0i64;
            let status=unsafe{nexus_compute_evaluate(data.as_ptr(),data.len(),&mut value)};
            Some([i64::from(status),value])
        })).ok().flatten().unwrap_or([2,0]);
        match env.new_long_array(2){
            Ok(array) if env.set_long_array_region(&array,0,&result).is_ok()=>array.into_raw(),
            _=>std::ptr::null_mut(),
        }
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn abi_checks(){
        let mut v=99;
        let good=b"2 3 +";
        assert_eq!(unsafe{nexus_compute_evaluate(good.as_ptr(),good.len(),&mut v)},0);
        assert_eq!(v,5);
        let bad=b"1 0 /";
        assert_eq!(unsafe{nexus_compute_evaluate(bad.as_ptr(),bad.len(),&mut v)},1);
        assert_eq!(v,5);
        assert_eq!(unsafe{nexus_compute_evaluate(std::ptr::null(),1,&mut v)},2);
        assert_eq!(unsafe{nexus_compute_evaluate(good.as_ptr(),MAX_EXPRESSION_BYTES+1,&mut v)},2);
    }
}
