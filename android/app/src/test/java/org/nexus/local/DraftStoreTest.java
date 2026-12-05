package org.nexus.local;
import android.content.Context;
import android.database.Cursor;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.SQLiteMode;
import static org.junit.Assert.*;
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@SQLiteMode(SQLiteMode.Mode.NATIVE)
public class DraftStoreTest {
    private Context context;
    private DraftStore store;
    @Before public void setup(){
        context=RuntimeEnvironment.getApplication();
        context.deleteDatabase("drafts.db");
        store=new DraftStore(context);
    }
    @After public void cleanup(){
        if(store!=null)store.close();
        context.deleteDatabase("drafts.db");
    }
    @Test public void paginationAndSorting(){
        for(int i=0;i<45;i++)store.save(0,String.format(java.util.Locale.ROOT,"Note %02d",44-i),"Content");
        DraftStore.Page a=store.page("Note",0,20,true);
        DraftStore.Page b=store.page("Note",20,20,true);
        DraftStore.Page c=store.page("Note",40,20,true);
        assertEquals(45,a.total);assertEquals(20,a.drafts.size());assertEquals(20,b.drafts.size());assertEquals(5,c.drafts.size());
        assertEquals("Note 00",a.drafts.get(0).title);
        assertEquals("Note 20",b.drafts.get(0).title);
        assertEquals(40,store.page("Note",100,20,true).offset);
        assertEquals(0,store.page("Unknown",100,20,true).total);
    }
    @Test public void freshLibraryCrudAndReopen(){
        assertTrue(store.search("").isEmpty());
        try(Cursor c=store.getReadableDatabase().rawQuery("PRAGMA secure_delete",null)){
            assertTrue(c.moveToFirst());assertEquals(1,c.getInt(0));
        }
        long id=store.save(0,"Science","Water and 100% safe text");
        assertEquals(1,store.search("water").size());
        assertEquals(1,store.search("100%").size());
        assertTrue(store.search("_").isEmpty());
        assertEquals(id,store.save(id,"Science revised","Éducation"));
        assertEquals("Science revised",store.find(id).title);
        assertNull(store.find(-1));
        store.close();store=new DraftStore(context);
        assertEquals("Éducation",store.search("Science").get(0).text);
        store.remove(id);
        assertTrue(store.search("").isEmpty());
    }
}
