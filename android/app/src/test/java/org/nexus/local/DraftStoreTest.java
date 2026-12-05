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
