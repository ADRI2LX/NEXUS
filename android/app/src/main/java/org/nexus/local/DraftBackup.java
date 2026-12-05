package org.nexus.local;

import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONException;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

final class DraftBackup {
    static final int MAX_BYTES=4*1024*1024;
    static final String FORMAT="nexus-drafts-v1";
    static final class Entry{
        final String title,body;
        Entry(String title,String body){
            if(!DraftRules.valid(title,body))throw new IllegalArgumentException("Invalid draft");
            this.title=title.trim();this.body=body;
        }
    }
    static byte[] encode(List<Entry> entries)throws IOException{
        if(entries.size()>DraftStore.LIMIT)throw new IOException("Too many drafts");
        try{
            JSONArray rows=new JSONArray();
            int total=0;
            for(Entry e:entries){
                JSONObject row=new JSONObject().put("title",e.title).put("body",e.body);
                total+=row.toString().getBytes(StandardCharsets.UTF_8).length+1;
                if(total>MAX_BYTES)throw new IOException("Backup exceeds limit");
                rows.put(row);
            }
            byte[] result=new JSONObject().put("format",FORMAT).put("drafts",rows).toString().getBytes(StandardCharsets.UTF_8);
            if(result.length>MAX_BYTES)throw new IOException("Backup exceeds limit");
            return result;
        }catch(JSONException e){throw new IOException("Invalid backup",e);}
    }
    static List<Entry> decode(InputStream in)throws IOException{
        if(in==null)throw new IOException("Missing backup");
        ByteArrayOutputStream data=new ByteArrayOutputStream();
        byte[] buffer=new byte[8192];int n;
        while((n=in.read(buffer))!=-1){
            if(n==0||data.size()+n>MAX_BYTES)throw new IOException("Backup exceeds limit");
            data.write(buffer,0,n);
        }
        String text=StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(data.toByteArray())).toString();
        try{
            org.json.JSONTokener tokener=new org.json.JSONTokener(text);
            Object value=tokener.nextValue();
            if(!(value instanceof JSONObject)||tokener.nextClean()!=0)throw new IOException("Invalid backup");
            JSONObject root=(JSONObject)value;
            if(root.length()!=2||!FORMAT.equals(root.get("format")))throw new IOException("Unknown backup format");
            JSONArray rows=root.getJSONArray("drafts");
            if(rows.length()>DraftStore.LIMIT)throw new IOException("Too many drafts");
            List<Entry> entries=new ArrayList<>();
            for(int i=0;i<rows.length();i++){
                JSONObject row=rows.getJSONObject(i);
                Object title=row.get("title"),body=row.get("body");
                if(row.length()!=2||!(title instanceof String)||!(body instanceof String))throw new IOException("Invalid draft");
                entries.add(new Entry((String)title,(String)body));
            }
            return entries;
        }catch(JSONException|IllegalArgumentException e){throw new IOException("Invalid backup",e);}
    }
    private DraftBackup(){}
}
