"""The native IFX reference keeps other patches and rejects incomplete inputs."""
import hashlib
import unittest

from native_ifx_quiet_cases import reference_program


class Reference(unittest.TestCase):
    def test_only_the_owned_changes_are_undone(self):
        original = bytes(range(16))
        patched = bytearray(original)
        patched[2:4] = b'\x44\x55'
        patched[12] = 100
        patch = dict(changes=[dict(file=2, bytes='4455', expect=hashlib.sha256(original[2:4]).hexdigest())])
        reference = reference_program(original, bytes(patched), patch)
        self.assertEqual(reference[2:4], original[2:4])
        self.assertEqual(reference[12], 100)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            reference_program(original, original, patch)
        with self.assertRaisesRegex(ValueError, 'another original'):
            reference_program(bytes(16), bytes(patched), patch)


if __name__ == '__main__':
    unittest.main()
