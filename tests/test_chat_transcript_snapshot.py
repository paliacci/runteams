"""A device cursor must belong to the connection that supplies its messages."""
import sqlite3
import unittest

from runteams_core.storage import device_data


class ChatPageIdentityTests(unittest.TestCase):
    def test_identity_is_scoped_to_the_active_connection_and_indexed_chat(self):
        with sqlite3.connect(':memory:') as device, sqlite3.connect(':memory:') as other:
            device.row_factory = sqlite3.Row
            device.execute('CREATE TABLE device_chat_index(chat_id INTEGER PRIMARY KEY, identity TEXT)')
            device.execute("INSERT INTO device_chat_index VALUES(7, 'epoch-a')")
            state = {'connection': device, 'scope': {'library_id': 'library-a'}}
            token = device_data._active.set(state)
            try:
                self.assertEqual(device_data.chat_page_identity(device, 7), ('library-a', 'epoch-a'))
                self.assertIsNone(device_data.chat_page_identity(device, 8))
                self.assertIsNone(device_data.chat_page_identity(other, 7))
            finally:
                device_data._active.reset(token)
            self.assertIsNone(device_data.chat_page_identity(device, 7))
