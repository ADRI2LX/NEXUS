package org.nexus.local;
import org.junit.Test;
import org.junit.Rule;
import org.junit.rules.TemporaryFolder;
import java.io.File;
import java.nio.file.Files;
import java.util.Map;
import static org.junit.Assert.*;

public class MobileSecurityStatusTest {
    @Rule public TemporaryFolder temp=new TemporaryFolder();
    @Test public void reportDistinguishesSelectionAndActualFilePresence()throws Exception{
        File active=new File(temp.getRoot(),"private-active-path");
        File legacy=temp.newFile("legacy");
        Files.write(legacy.toPath(),new byte[]{42});
        Map<String,String> status=MobileSecurityStatus.report(true,false,true,active,legacy,new File(temp.getRoot(),"recovery"));
        assertEquals("encrypted_selected",status.get("active_mode"));
        assertEquals("missing",status.get("active_file"));
        assertEquals("present_unverified",status.get("legacy_file"));
        assertEquals("not_performed",status.get("backup_verification"));
        assertEquals("false",status.get("production_certified"));
        assertFalse(status.toString().contains("private-active-path"));
    }
    @Test public void metadataDoesNotTreatEmptyOrDirectoryAsValid()throws Exception{
        assertEquals("empty",MobileSecurityStatus.fileState(temp.newFile()));
        assertEquals("not_regular",MobileSecurityStatus.fileState(temp.getRoot()));
        File f=temp.newFile();Files.write(f.toPath(),new byte[]{1});
        assertEquals("present_unverified",MobileSecurityStatus.fileState(f));
    }
}
