from io import BytesIO
from unittest import TestCase
from web.courts import read_upload
from web.auth import AuthError

class MobileUpload(TestCase):
    def test_streamed_upload_without_length(self):
        self.assertEqual(read_upload({'wsgi.input':BytesIO(b'photo'),'wsgi.input_terminated':True},10),b'photo')
        self.assertEqual(read_upload({'CONTENT_LENGTH':'','wsgi.input':BytesIO(b'photo'),'wsgi.input_terminated':True},10),b'photo')

    def test_streamed_upload_is_bounded(self):
        with self.assertRaises(AuthError) as error:
            read_upload({'wsgi.input':BytesIO(b'123456'),'wsgi.input_terminated':True},5)
        self.assertEqual(error.exception.status,413)
        with self.assertRaises(AuthError):read_upload({'wsgi.input':BytesIO(b'abc')},10)

    def test_declared_upload_checks_completeness(self):
        self.assertEqual(read_upload({'CONTENT_LENGTH':'3','wsgi.input':BytesIO(b'abc')},10),b'abc')
        with self.assertRaises(AuthError):read_upload({'CONTENT_LENGTH':'8','wsgi.input':BytesIO(b'abc')},10)
