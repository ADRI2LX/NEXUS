package org.nexus.local;
import java.nio.charset.StandardCharsets;
final class NativeCompute {
    private static final boolean LOADED;
    static {
        boolean ok;
        try { System.loadLibrary("nexus_mobile_core"); ok=true; }
        catch(UnsatisfiedLinkError e){ok=false;}
        LOADED=ok;
    }
    private static native long[] evaluateNative(byte[] expression);
    private static native byte[] discoverNative(byte[] target);
    private static native byte[] inspectNative(byte[] capsule);
    private static native byte[] libraryNative(byte[] request);
    static String library(java.io.File root,String action,String id,String capsule) throws org.json.JSONException {
        return library(root,action,id,capsule,"");
    }
    static String library(java.io.File root,String action,String id,String capsule,String clientPin) throws org.json.JSONException {
        if(!LOADED)throw new IllegalStateException("Rust kernel unavailable");
        byte[] input=new org.json.JSONObject().put("root",root.getAbsolutePath()).put("action",action).put("id",id).put("capsule",capsule).put("client_pin",clientPin).toString().getBytes(StandardCharsets.UTF_8);
        if(input.length>4194304)throw new IllegalArgumentException("Library request too large");
        byte[] result=libraryNative(input);
        if(result==null||result.length>4194304)throw new IllegalStateException("Signed library operation rejected");
        return new String(result,StandardCharsets.UTF_8);
    }
    private static native byte[] updateNative(byte[] request);
    static org.json.JSONObject inspect(byte[] capsule) throws org.json.JSONException {
        if(!LOADED||capsule.length==0||capsule.length>524288)throw new IllegalArgumentException("Invalid capsule");
        byte[] result=inspectNative(capsule);
        if(result==null||result.length>524288)throw new IllegalArgumentException("Invalid signature or content");
        return new org.json.JSONObject(new String(result,StandardCharsets.UTF_8));
    }
    static org.json.JSONObject checkUpdate(String manifest,String signer,String current) throws org.json.JSONException {
        return checkUpdate(manifest,signer,current,null);
    }
    static org.json.JSONObject checkUpdate(String manifest,String signer,String current,java.io.File path) throws org.json.JSONException {
        if(!LOADED)throw new IllegalStateException("Rust kernel unavailable");
        org.json.JSONObject request=new org.json.JSONObject().put("manifest",manifest).put("signer",signer).put("current",current).put("platform","android");
        if(path!=null)request.put("package_path",path.getAbsolutePath());
        byte[] input=request.toString().getBytes(StandardCharsets.UTF_8);
        if(input.length>32768)throw new IllegalArgumentException("Manifest too large");
        byte[] result=updateNative(input);
        if(result==null)throw new IllegalArgumentException("Invalid manifest");
        return new org.json.JSONObject(new String(result,StandardCharsets.UTF_8));
    }
    static org.json.JSONArray discover(String target) throws org.json.JSONException {
        if(!LOADED)throw new IllegalStateException("Rust kernel unavailable");
        byte[] bytes=target.getBytes(StandardCharsets.UTF_8);
        if(bytes.length==0||bytes.length>64)throw new IllegalArgumentException("Invalid target");
        byte[] result=discoverNative(bytes);
        if(result==null||result.length>32768)throw new IllegalStateException("Discovery rejected");
        return new org.json.JSONArray(new String(result,StandardCharsets.UTF_8));
    }
    static long evaluate(String expression){
        if(!LOADED)throw new IllegalStateException("Rust kernel unavailable");
        byte[] bytes=expression.getBytes(StandardCharsets.UTF_8);
        if(bytes.length==0||bytes.length>16384)throw new IllegalArgumentException("Expression size");
        long[] result=evaluateNative(bytes);
        if(result==null||result.length!=2||result[0]==2)throw new IllegalStateException("Rust bridge error");
        if(result[0]!=0)throw new IllegalArgumentException("Invalid expression");
        return result[1];
    }
    private NativeCompute(){}
}
