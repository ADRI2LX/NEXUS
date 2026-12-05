"""Minimal Python client for the read-only NEXUS loopback HTTP API."""
import json
import urllib.request
from urllib.parse import urlencode
from assistant import NoRedirect
MAX_RESPONSE=8*1024*1024
class Client:
    def __init__(self,port=8080):
        if type(port) is not int or not 1024<=port<=65535:raise ValueError("invalid local port")
        self.base=f"http://127.0.0.1:{port}/api/v1/"
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def _get(self,endpoint,**params):
        req=urllib.request.Request(self.base+endpoint+("?" + urlencode(params) if params else ""),headers={"Accept":"application/json"})
        with self.opener.open(req,timeout=40) as r:
            if r.headers.get_content_type()!="application/json":raise ValueError("unexpected API response")
            data=r.read(MAX_RESPONSE+1)
        if len(data)>MAX_RESPONSE:raise ValueError("response exceeds limit")
        return json.loads(data)
    def version(self):return self._get("version")
    def browse(self,offset=0,limit=20):return self._get("browse",offset=offset,limit=limit)
    def search(self,query,mode="lexical"):return self._get("search",q=query,mode=mode)
    def document(self,revision):return self._get("document",id=revision)
    def provenance(self,revision):return self._get("provenance",id=revision)
    def quote(self,revision,quote):return self._get("quote",id=revision,quote=quote)
    def experiment(self,revision):return self._get("experiment",id=revision)
    def audit(self):return self._get("audit")
