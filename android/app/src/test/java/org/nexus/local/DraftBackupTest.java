package org.nexus.local;
import android.content.Context;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.SQLiteMode;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.List;
import static org.junit.Assert.*;
@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@SQLiteMode(SQLiteMode.Mode.NATIVE)
public class DraftBackupTest {
    @Test public void sharedFixture()throws Exception{
        try(java.io.InputStream in=new java.io.FileInputStream(System.getProperty("nexus.fixture"))){
            List<DraftBackup.Entry> rows=DraftBackup.decode(in);
            assertEquals(2,rows.size());assertEquals("Éducation",rows.get(0).title);
            assertTrue(rows.get(0).body.contains("水"));
        }
    }
    @Test public void roundTripAndMerge()throws Exception{
        Context context=RuntimeEnvironment.getApplication();
        context.deleteDatabase("drafts.db");
        try(DraftStore store=new DraftStore(context)){
            store.save(0,"Éducation","Maji");
            byte[] bytes=DraftBackup.encode(store.backup());
            List<DraftBackup.Entry> rows=DraftBackup.decode(new ByteArrayInputStream(bytes));
            assertEquals("Maji",rows.get(0).body);
            assertEquals(0,store.restore(rows));
            assertEquals(1,store.restore(List.of(new DraftBackup.Entry("Éducation","Different content"))));
            assertEquals(2,store.search("").size());
            assertEquals(0,store.restore(rows));
            assertThrows(IOException.class,()->DraftBackup.decode(new ByteArrayInputStream("{\"format\":\"bad\"}".getBytes(StandardCharsets.UTF_8))));
        }finally{context.deleteDatabase("drafts.db");}
    }
}
