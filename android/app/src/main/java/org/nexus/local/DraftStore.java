package org.nexus.local;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import java.util.ArrayList;
import java.util.List;

final class DraftStore extends SQLiteOpenHelper {
    static final int LIMIT=1000;
    static final class Draft {
        final long id; final String title,text;
        Draft(long id,String title,String text){this.id=id;this.title=title;this.text=text;}
    }
    private final ActiveDraftStore active;
    DraftStore(Context c){this(c,new ActiveDraftStore(c));}
    DraftStore(Context c,ActiveDraftStore active){super(c,"drafts.db",null,1);this.active=active;}
    boolean isEncrypted(){synchronized(DraftStore.class){return active.selected();}}
    void migrateActive(){
        synchronized(DraftStore.class){
            if(active.selected())throw new IllegalStateException("Active encryption already selected");
            List<ActiveDraftStore.Row> rows=new ArrayList<>();long bytes=0;
            try(Cursor c=getReadableDatabase().rawQuery("SELECT id,title,body,updated FROM drafts ORDER BY id",null)){
                while(c.moveToNext()){
                    if(rows.size()>=LIMIT)throw new IllegalStateException("Draft limit");
                    String title=c.getString(1),body=c.getString(2);
                    bytes+=title.getBytes(java.nio.charset.StandardCharsets.UTF_8).length+body.getBytes(java.nio.charset.StandardCharsets.UTF_8).length;
                    if(bytes>DraftBackup.MAX_BYTES)throw new IllegalStateException("Migration exceeds encrypted storage limit");
                    rows.add(new ActiveDraftStore.Row(c.getLong(0),title,body,c.getLong(3)));
                }
            }
            active.create(rows);
            List<ActiveDraftStore.Row> verified=active.load();
            if(verified.size()!=rows.size())throw new IllegalStateException("Migration verification failed");
            for(int i=0;i<rows.size();i++){
                ActiveDraftStore.Row a=rows.get(i),b=verified.get(i);
                if(a.id!=b.id||a.updated!=b.updated||!a.title.equals(b.title)||!a.body.equals(b.body))
                    throw new IllegalStateException("Migration verification failed");
            }
        }
    }
    @Override public void onCreate(SQLiteDatabase db){
        db.execSQL("CREATE TABLE drafts(id INTEGER PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, updated INTEGER NOT NULL)");
    }
    @Override public void onUpgrade(SQLiteDatabase db,int oldVersion,int newVersion){throw new IllegalStateException("Unsupported migration");}
    @Override public void onConfigure(SQLiteDatabase db){
        super.onConfigure(db);
        // This PRAGMA returns a row, so execSQL is not appropriate.
        try(Cursor c=db.rawQuery("PRAGMA secure_delete=ON",null)){
            if(!c.moveToFirst()||c.getInt(0)!=1)throw new IllegalStateException("SQLite configuration failed");
        }
    }
    static final class Conflict extends IllegalStateException {
        Conflict(){super("Draft changed; reopen before saving or deleting");}
    }
    private void checkOriginal(long id,String originalTitle,String originalBody){
        Draft current=find(id);
        if(current==null||!current.title.equals(originalTitle)||!current.text.equals(originalBody))throw new Conflict();
    }
    long saveChecked(long id,String title,String body,String originalTitle,String originalBody){
        synchronized(DraftStore.class){
            if(id!=0)checkOriginal(id,originalTitle,originalBody);
            return save(id,title,body);
        }
    }
    void removeChecked(long id,String originalTitle,String originalBody){
        synchronized(DraftStore.class){checkOriginal(id,originalTitle,originalBody);remove(id);}
    }
    long save(long id,String title,String body){
        synchronized(DraftStore.class){
            if(active.selected())return active.save(id,title,body);

        if(!DraftRules.valid(title,body))throw new IllegalArgumentException("Invalid draft");
        SQLiteDatabase db=getWritableDatabase();
        ContentValues v=new ContentValues();
        v.put("title",title.trim());v.put("body",body);v.put("updated",System.currentTimeMillis());
        db.beginTransaction();
        try{
            long result=id;
            if(id==0){
                try(Cursor c=db.rawQuery("SELECT count(*) FROM drafts",null)){
                    c.moveToFirst();if(c.getInt(0)>=LIMIT)throw new IllegalStateException("Draft limit reached");
                }
                result=db.insertOrThrow("drafts",null,v);
            }else if(db.update("drafts",v,"id=?",new String[]{Long.toString(id)})!=1)throw new IllegalArgumentException("Missing draft");
            db.setTransactionSuccessful();
            return result;
        }finally{db.endTransaction();}
    
        }
    }
    Draft find(long id){
        synchronized(DraftStore.class){
            if(active.selected())return active.find(id);

        try(Cursor c=getReadableDatabase().rawQuery("SELECT id,title,body FROM drafts WHERE id=?",new String[]{Long.toString(id)})){
            if(!c.moveToFirst())return null;
            return new Draft(c.getLong(0),c.getString(1),c.getString(2));
        }
    
        }
    }
    static final class Page{
        final List<Draft> drafts;final int total,offset;
        Page(List<Draft> drafts,int total,int offset){this.drafts=drafts;this.total=total;this.offset=offset;}
    }
    private static final String MATCH="title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\'";
    List<Draft> search(String query){return page(query,0,100,false).drafts;}
    Page page(String query,int offset,int limit,boolean alphabetical){
        synchronized(DraftStore.class){
            if(active.selected())return active.page(query,offset,limit,alphabetical);

        if(offset<0||offset>LIMIT||limit<1||limit>100)throw new IllegalArgumentException("Page limit");
        String pattern=DraftRules.pattern(query);
        SQLiteDatabase db=getReadableDatabase();
        int total;
        try(Cursor c=db.rawQuery("SELECT count(*) FROM drafts WHERE "+MATCH,new String[]{pattern,pattern})){
            c.moveToFirst();total=c.getInt(0);
        }
        offset=Math.min(offset,total==0?0:((total-1)/limit)*limit);
        List<Draft> results=new ArrayList<>();
        String order=alphabetical?"title COLLATE NOCASE ASC,id ASC":"updated DESC,id DESC";
        try(Cursor c=db.rawQuery("SELECT id,title,body FROM drafts WHERE "+MATCH+" ORDER BY "+order+" LIMIT ? OFFSET ?",new String[]{pattern,pattern,Integer.toString(limit),Integer.toString(offset)})){
            while(c.moveToNext())results.add(new Draft(c.getLong(0),c.getString(1),c.getString(2)));
        }
        return new Page(results,total,offset);
    
        }
    }
    List<DraftBackup.Entry> backup(){
        synchronized(DraftStore.class){
            if(active.selected())return active.backup();

        List<DraftBackup.Entry> rows=new ArrayList<>();
        long bytes=0;
        try(Cursor c=getReadableDatabase().rawQuery("SELECT title,body FROM drafts ORDER BY id",null)){
            while(c.moveToNext()){
                String title=c.getString(0),body=c.getString(1);
                bytes+=title.getBytes(java.nio.charset.StandardCharsets.UTF_8).length+body.getBytes(java.nio.charset.StandardCharsets.UTF_8).length;
                if(bytes>DraftBackup.MAX_BYTES||rows.size()>=LIMIT)throw new IllegalStateException("Backup exceeds limit");
                rows.add(new DraftBackup.Entry(title,body));
            }
        }
        return rows;
    
        }
    }
    int restore(List<DraftBackup.Entry> entries){
        synchronized(DraftStore.class){
            if(active.selected())return active.restore(entries);

        if(entries.size()>LIMIT)throw new IllegalArgumentException("Too many drafts");
        SQLiteDatabase db=getWritableDatabase();db.beginTransaction();
        try{
            int count;
            try(Cursor c=db.rawQuery("SELECT count(*) FROM drafts",null)){c.moveToFirst();count=c.getInt(0);}
            int added=0;
            for(DraftBackup.Entry e:entries){
                try(Cursor c=db.rawQuery("SELECT 1 FROM drafts WHERE title=? AND body=? LIMIT 1",new String[]{e.title,e.body})){
                    if(c.moveToFirst())continue;
                }
                if(count+added>=LIMIT)throw new IllegalStateException("Draft limit reached");
                ContentValues v=new ContentValues();v.put("title",e.title);v.put("body",e.body);v.put("updated",System.currentTimeMillis());
                db.insertOrThrow("drafts",null,v);added++;
            }
            db.setTransactionSuccessful();return added;
        }finally{db.endTransaction();}
    
        }
    }
    void remove(long id){
        synchronized(DraftStore.class){
            if(active.selected()){active.remove(id);return;}
getWritableDatabase().delete("drafts","id=?",new String[]{Long.toString(id)});
        }
    }
}
