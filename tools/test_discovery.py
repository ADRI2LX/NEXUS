import socket
import threading
import unittest
import discovery

class DiscoveryTests(unittest.TestCase):
    def test_loopback(self):
        stop=threading.Event()
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
            thread=threading.Thread(target=discovery.serve,args=(sock,7878,stop))
            thread.start()
            try:
                self.assertEqual(discovery.scan("127.0.0.1",port,0.5),[{"ip":"127.0.0.1","tls_port":7878,"verified":False}])
            finally:
                stop.set()
                thread.join(timeout=2)
    def test_invalid_packets(self):
        for data in (b"{}",b"not json",b"x"*513,b"[]"):
            self.assertIsNone(discovery.decode(data))
if __name__=="__main__":unittest.main()
