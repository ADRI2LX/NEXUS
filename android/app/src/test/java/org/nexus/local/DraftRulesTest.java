package org.nexus.local;
import org.junit.Test;
import static org.junit.Assert.*;
public class DraftRulesTest {
    @Test public void validation(){
        assertTrue(DraftRules.valid("Éducation","Texte"));
        assertFalse(DraftRules.valid(" ","text"));
        assertFalse(DraftRules.valid("title"," "));
        assertFalse(DraftRules.valid("x".repeat(201),"text"));
        assertEquals("%a\\%b\\_c\\\\d%",DraftRules.pattern("a%b_c\\d"));
    }
}
