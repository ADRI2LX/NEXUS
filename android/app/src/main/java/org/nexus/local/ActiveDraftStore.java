package org.nexus.local;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.AtomicFile;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.util.*;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import org.json.*;

/** Opt-in active draft storage. All file payloads are authenticated ciphertext.
 * Calls are serialized by DraftStore.class; never falls back to legacy SQLite.
 */
final class ActiveDraftStore {
    private static final String ALIAS="org.nexus.local.active-drafts.v1";
    private static final String LEGACY_FORMAT="nexus-active-drafts-v1";
    private static final String FORMAT="nexus-active-drafts-v2";
    private static final int MAX=DraftBackup.MAX_BYTES;
    interface Keys { SecretKey get(boolean create)throws GeneralSecurityException,IOException; }
    static final class Row {
        final long id,updated;
        final String title,body;
        Row(long id,String title,String body,long updated){this.id=id;this.title=title;this.body=body;this.updated=updated;}
        DraftStore.Draft draft(){return new DraftStore.Draft(id,title,body);}
    }
    private static final class State {
        final List<Row> rows;
        long highWater;
        State(List<Row> rows,long highWater){this.rows=rows;this.highWater=highWater;}
        long allocate(){
            if(highWater==Long.MAX_VALUE)throw new IllegalStateException("Draft ID exhausted");
            return ++highWater;
        }
    }
    private static long maxId(List<Row> rows){
        long max=0;for(Row row:rows)max=Math.max(max,row.id);return max;
    }
    private final AtomicFile file;
    private final SharedPreferences preferences;
    private final Keys keys;
    ActiveDraftStore(Context context){
        this(context,null);
    }
    ActiveDraftStore(Context context,Keys testKeys){
        file=new AtomicFile(new File(context.getNoBackupFilesDir(),"drafts-active.nxd"));
        preferences=context.getSharedPreferences("nexus-active-drafts",Context.MODE_PRIVATE);
        keys=testKeys==null?this::deviceKey:testKeys;
    }
    private boolean artifacts(){
        String path=file.getBaseFile().getPath();
        return file.getBaseFile().exists()||new File(path+".bak").exists()||new File(path+".new").exists();
    }
    boolean selected(){return preferences.getBoolean("encrypted",false)||artifacts();}
    private SecretKey deviceKey(boolean create)throws GeneralSecurityException,IOException{
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");store.load(null);
        if(store.containsAlias(ALIAS)){
            java.security.Key key=store.getKey(ALIAS,null);
            if(!(key instanceof SecretKey))throw new GeneralSecurityException("Invalid active draft key");
            return (SecretKey)key;
        }
        if(!create||selected())throw new GeneralSecurityException("Active draft key unavailable");
        KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build());
        return generator.generateKey();
    }
    private byte[] read()throws IOException{
        try(InputStream in=file.openRead();ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] chunk=new byte[8192];int n;
            while((n=in.read(chunk))!=-1){
                if(n==0||out.size()+n>MAX+36)throw new IOException("Active drafts exceed limit");
                out.write(chunk,0,n);
            }
            return out.toByteArray();
        }
    }
    private static byte[] encode(State state)throws JSONException,IOException{
        List<Row> rows=state.rows;
        if(state.highWater<maxId(rows))throw new IOException("Invalid ID counter");
        if(rows.size()>DraftStore.LIMIT)throw new IOException("Draft limit");
        JSONArray array=new JSONArray();Set<Long> seen=new HashSet<>();long bytes=0;
        for(Row row:rows){
            if(row.id<=0||row.updated<0||!seen.add(row.id)||!DraftRules.valid(row.title,row.body))
                throw new IOException("Invalid active draft");
            JSONObject object=new JSONObject().put("id",row.id).put("updated",row.updated).put("title",row.title).put("body",row.body);
            bytes+=object.toString().getBytes(StandardCharsets.UTF_8).length+1;
            if(bytes>MAX)throw new IOException("Encrypted draft library exceeds 4 MiB");
            array.put(object);
        }
        byte[] data=new JSONObject().put("format",FORMAT).put("high_water",state.highWater).put("rows",array).toString().getBytes(StandardCharsets.UTF_8);
        if(data.length>MAX)throw new IOException("Encrypted draft library exceeds 4 MiB");
        return data;
    }
    private static State decode(byte[] plain)throws IOException,JSONException{
        if(plain.length>MAX)throw new IOException("Active draft limit");
        String text=StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(plain)).toString();
        JSONTokener parser=new JSONTokener(text);
        Object value=parser.nextValue();
        if(!(value instanceof JSONObject)||parser.nextClean()!=0)throw new IOException("Invalid draft library");
        JSONObject root=(JSONObject)value;
        boolean legacy=LEGACY_FORMAT.equals(root.get("format"));
        if(legacy?root.length()!=2:root.length()!=3||!FORMAT.equals(root.get("format")))throw new IOException("Unknown format");
        JSONArray array=root.getJSONArray("rows");
        if(array.length()>DraftStore.LIMIT)throw new IOException("Draft limit");
        List<Row> rows=new ArrayList<>();Set<Long> seen=new HashSet<>();
        for(int i=0;i<array.length();i++){
            JSONObject item=array.getJSONObject(i);
            Object id=item.get("id"),updated=item.get("updated"),title=item.get("title"),body=item.get("body");
            if(item.length()!=4||!(id instanceof Integer||id instanceof Long)||!(updated instanceof Integer||updated instanceof Long)||
                    !(title instanceof String)||!(body instanceof String))throw new IOException("Invalid draft");
            long number=((Number)id).longValue(),time=((Number)updated).longValue();
            if(number<=0||time<0||!seen.add(number)||!DraftRules.valid((String)title,(String)body))throw new IOException("Invalid draft");
            rows.add(new Row(number,(String)title,(String)body,time));
        }
        long highWater=maxId(rows);
        if(!legacy){
            Object counter=root.get("high_water");
            if(!(counter instanceof Integer||counter instanceof Long)||((Number)counter).longValue()<highWater)
                throw new IOException("Invalid ID counter");
            highWater=((Number)counter).longValue();
        }
        return new State(rows,highWater);
    }
    List<Row> load(){return loadState().rows;}
    private State loadState(){
        try{
            byte[] plain=DeviceDraftVault.open(keys.get(false),read());
            try{return decode(plain);}finally{Arrays.fill(plain,(byte)0);}
        }catch(GeneralSecurityException|IOException|JSONException e){throw new IllegalStateException("Encrypted drafts unavailable",e);}
    }
    void create(List<Row> rows){write(new State(rows,maxId(rows)),true);}
    private void write(State state,boolean create){
        if(create==selected())throw new IllegalStateException("Unexpected active draft state");
        try{
            SecretKey key=keys.get(create);
            byte[] plain=encode(state);
            byte[] envelope;
            try{
                envelope=DeviceDraftVault.seal(key,plain);
                byte[] checked=DeviceDraftVault.open(key,envelope);
                try{if(!Arrays.equals(plain,checked))throw new GeneralSecurityException("Verification failed");}
                finally{Arrays.fill(checked,(byte)0);}
            }finally{Arrays.fill(plain,(byte)0);}
            FileOutputStream output=file.startWrite();
            try{output.write(envelope);output.getFD().sync();file.finishWrite(output);}
            catch(IOException|RuntimeException e){file.failWrite(output);throw e;}
            if(!Arrays.equals(envelope,read()))throw new IOException("Publication failed");
            if(create&&!preferences.edit().putBoolean("encrypted",true).commit())
                throw new IOException("Storage selection could not be persisted");
        }catch(GeneralSecurityException|IOException|JSONException e){throw new IllegalStateException("Encrypted draft write failed",e);}
    }
    long save(long id,String title,String body){
        if(!DraftRules.valid(title,body))throw new IllegalArgumentException("Invalid draft");
        State state=loadState();List<Row> rows=state.rows;long now=System.currentTimeMillis();
        if(id==0){
            if(rows.size()>=DraftStore.LIMIT)throw new IllegalStateException("Draft limit reached");
            id=state.allocate();rows.add(new Row(id,title.trim(),body,now));
        }else{
            boolean found=false;
            for(int i=0;i<rows.size();i++)if(rows.get(i).id==id){rows.set(i,new Row(id,title.trim(),body,now));found=true;break;}
            if(!found)throw new IllegalArgumentException("Missing draft");
        }
        write(state,false);return id;
    }
    DraftStore.Draft find(long id){for(Row row:load())if(row.id==id)return row.draft();return null;}
    private static String asciiFold(String text){
        StringBuilder b=new StringBuilder(text.length());
        for(int i=0;i<text.length();i++){char c=text.charAt(i);b.append(c>='A'&&c<='Z'?(char)(c+32):c);}
        return b.toString();
    }
    DraftStore.Page page(String query,int offset,int limit,boolean alphabetical){
        DraftRules.pattern(query);
        if(offset<0||offset>DraftStore.LIMIT||limit<1||limit>100)throw new IllegalArgumentException("Page limit");
        String needle=asciiFold(query);List<Row> rows=load();
        rows.removeIf(r->!asciiFold(r.title).contains(needle)&&!asciiFold(r.body).contains(needle));
        Comparator<Row> order=alphabetical?Comparator.comparing((Row r)->asciiFold(r.title)).thenComparingLong(r->r.id):
            Comparator.comparingLong((Row r)->r.updated).reversed().thenComparing(Comparator.comparingLong((Row r)->r.id).reversed());
        rows.sort(order);
        int total=rows.size();offset=Math.min(offset,total==0?0:((total-1)/limit)*limit);
        List<DraftStore.Draft> page=new ArrayList<>();
        for(int i=offset;i<Math.min(total,offset+limit);i++)page.add(rows.get(i).draft());
        return new DraftStore.Page(page,total,offset);
    }
    List<DraftBackup.Entry> backup(){
        List<Row> rows=load();rows.sort(Comparator.comparingLong(r->r.id));
        List<DraftBackup.Entry> result=new ArrayList<>();
        for(Row row:rows)result.add(new DraftBackup.Entry(row.title,row.body));
        return result;
    }
    int restore(List<DraftBackup.Entry> entries){
        if(entries.size()>DraftStore.LIMIT)throw new IllegalArgumentException("Too many drafts");
        State state=loadState();List<Row> rows=state.rows;int initial=rows.size();
        for(DraftBackup.Entry entry:entries){
            boolean found=false;for(Row row:rows)if(row.title.equals(entry.title)&&row.body.equals(entry.body)){found=true;break;}
            if(!found){
                if(rows.size()>=DraftStore.LIMIT)throw new IllegalStateException("Draft limit reached");
                rows.add(new Row(state.allocate(),entry.title,entry.body,System.currentTimeMillis()));
            }
        }
        if(rows.size()!=initial)write(state,false);
        return rows.size()-initial;
    }
    void remove(long id){State state=loadState();if(state.rows.removeIf(r->r.id==id))write(state,false);}
}
