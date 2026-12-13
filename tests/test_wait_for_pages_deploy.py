import unittest
from scripts.wait_for_pages_deploy import decision

class PagesGuardTest(unittest.TestCase):
    def test_active(self):
        self.assertIsNotNone(decision([{"name":"pages build and deployment","status":"in_progress","head_sha":"x"}],"x",100))
    def test_complete(self):
        self.assertIsNone(decision([{"name":"pages build and deployment","status":"completed","head_sha":"x"}],"x",10))
    def test_recent_unseen(self):
        self.assertIsNotNone(decision([],"x",10))
    def test_old_unseen(self):
        self.assertIsNone(decision([],"x",61))
    def test_ignore_crawler(self):
        self.assertIsNone(decision([{"name":"monitor","status":"in_progress","head_sha":"x"}],"x",100))

if __name__ == "__main__":
    unittest.main()
