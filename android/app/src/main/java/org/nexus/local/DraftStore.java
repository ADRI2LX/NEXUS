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
    DraftStore(Context c){super(c,"drafts.db",null,1);}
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
    long save(long id,String title,String body){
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
    Draft find(long id){
        try(Cursor c=getReadableDatabase().rawQuery("SELECT id,title,body FROM drafts WHERE id=?",new String[]{Long.toString(id)})){
            if(!c.moveToFirst())return null;
            return new Draft(c.getLong(0),c.getString(1),c.getString(2));
        }
    }
    List<Draft> search(String query){
        String pattern=DraftRules.pattern(query);
        List<Draft> results=new ArrayList<>();
        try(Cursor c=getReadableDatabase().rawQuery("SELECT id,title,body FROM drafts WHERE title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\' ORDER BY updated DESC,id DESC LIMIT 100",new String[]{pattern,pattern})){
            while(c.moveToNext())results.add(new Draft(c.getLong(0),c.getString(1),c.getString(2)));
        }
        return results;
    }
    void remove(long id){getWritableDatabase().delete("drafts","id=?",new String[]{Long.toString(id)});}
}
