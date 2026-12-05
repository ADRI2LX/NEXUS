package org.nexus.local;

import android.content.Context;
import android.database.Cursor;
import java.io.File;
import java.nio.file.Files;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Collections;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import org.junit.*;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.SQLiteMode;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=34)
@SQLiteMode(SQLiteMode.Mode.NATIVE)
public class ActiveDraftStoreTest {
    private Context context;
    private File path;
    private SecretKey key;
    private DraftStore store;
    @Before public void setup()throws Exception{
        context=RuntimeEnvironment.getApplication();
        context.deleteDatabase("drafts.db");
        path=new File(context.getNoBackupFilesDir(),"drafts-active.nxd");
        clear();
        KeyGenerator generator=KeyGenerator.getInstance("AES");generator.init(256);key=generator.generateKey();
        store=new DraftStore(context,new ActiveDraftStore(context,create->key));
    }
    private void clear(){
        for(String suffix:new String[]{"",".bak",".new"})new File(path.getPath()+suffix).delete();
        context.getSharedPreferences("nexus-active-drafts",Context.MODE_PRIVATE).edit().clear().commit();
    }
    @After public void cleanup(){if(store!=null)store.close();clear();context.deleteDatabase("drafts.db");}
    @Test public void migrationPreservesIdDateAndRoutesAllOperations()throws Exception{
        long id=store.save(0,"Science","Original marker");
        long updated;
        try(Cursor c=store.getReadableDatabase().rawQuery("SELECT updated FROM drafts WHERE id="+id,null)){assertTrue(c.moveToFirst());updated=c.getLong(0);}
        store.migrateActive();
        assertTrue(store.isEncrypted());
        assertEquals(updated,new ActiveDraftStore(context,create->key).load().get(0).updated);
        assertEquals(id,store.find(id).id);
        assertEquals(id,store.save(id,"Updated","100% private"));
        assertEquals(1,store.search("100%").size());
        assertEquals(0,store.search("_").size());
        assertEquals(1,store.restore(Collections.singletonList(new DraftBackup.Entry("Second","Evidence"))));
        assertEquals(0,store.restore(Collections.singletonList(new DraftBackup.Entry("Second","Evidence"))));
        assertEquals(2,store.backup().size());
        assertFalse(new String(Files.readAllBytes(path.toPath()),StandardCharsets.UTF_8).contains("100% private"));
        try(Cursor c=store.getReadableDatabase().rawQuery("SELECT body FROM drafts WHERE id="+id,null)){assertTrue(c.moveToFirst());assertEquals("Original marker",c.getString(0));}
        store.close();store=new DraftStore(context,new ActiveDraftStore(context,create->key));
        assertEquals("100% private",store.find(id).text);
        store.remove(id);assertNull(store.find(id));
    }
    @Test public void damagedOrMissingCiphertextNeverFallsBack()throws Exception{
        long id=store.save(0,"Title","Original");
        store.migrateActive();
        byte[] bytes=Files.readAllBytes(path.toPath());bytes[bytes.length-1]^=1;Files.write(path.toPath(),bytes);
        try{store.find(id);fail("Corruption accepted");}catch(IllegalStateException expected){}
        assertTrue(path.delete());assertTrue(store.isEncrypted());
        try{store.save(id,"Title","Changed");fail("Missing vault recreated");}catch(IllegalStateException expected){}
    }
    @Test public void failedMigrationRetainsLegacy()throws Exception{
        long id=store.save(0,"Title","Original");
        try(DraftStore failing=new DraftStore(context,new ActiveDraftStore(context,create->{throw new java.security.GeneralSecurityException("key unavailable");}))){
            try{failing.migrateActive();fail("Migration accepted");}catch(IllegalStateException expected){}
        }
        assertFalse(store.isEncrypted());assertEquals("Original",store.find(id).text);
    }

    @Test public void deletedIdsAreNotReusedAfterReopen(){
        long first=store.save(0,"First","Original");
        store.migrateActive();
        long second=store.save(0,"Second","Evidence");
        store.remove(second);
        store.close();store=new DraftStore(context,new ActiveDraftStore(context,create->key));
        long third=store.save(0,"Third","New evidence");
        assertTrue(third>second);
        store.remove(first);store.remove(third);
        assertTrue(store.save(0,"Fourth","After empty library")>third);
    }
    @Test public void staleEditorCannotOverwriteOrDeleteNewerText(){
        long id=store.save(0,"Title","Original");
        store.migrateActive();
        store.saveChecked(id,"Updated","New text","Title","Original");
        try{store.saveChecked(id,"Stale","Old edit","Title","Original");fail("Stale save accepted");}
        catch(DraftStore.Conflict expected){}
        try{store.removeChecked(id,"Title","Original");fail("Stale delete accepted");}
        catch(DraftStore.Conflict expected){}
        assertEquals("New text",store.find(id).text);
    }
    @Test public void legacyEncryptedFormatRemainsReadableAndUpgrades()throws Exception{
        store.close();
        byte[] legacy="{\"format\":\"nexus-active-drafts-v1\",\"rows\":[{\"id\":17,\"updated\":1,\"title\":\"Old\",\"body\":\"Text\"}]}".getBytes(StandardCharsets.UTF_8);
        Files.write(path.toPath(),DeviceDraftVault.seal(key,legacy));
        store=new DraftStore(context,new ActiveDraftStore(context,create->key));
        assertEquals("Text",store.find(17).text);
        long id=store.save(0,"New","Evidence");
        assertEquals(18,id);
        store.remove(id);
        assertEquals(19,store.save(0,"Next","Evidence"));
    }
}
