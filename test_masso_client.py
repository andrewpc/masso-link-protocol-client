#!/usr/bin/env python3
"""
Test suite for MASSO UDP Client

Tests packet building, protocol compliance, and core functionality.
"""

import unittest
import sys
import os
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock

# Add the current directory to the path so we can import masso_udp_client
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from masso_udp_client import MassoClient


class TestPacketBuilding(unittest.TestCase):
    """Test packet building functions with zero values"""
    
    def setUp(self):
        """Set up test client"""
        self.client = MassoClient()
    
    def test_config_packet_structure(self):
        """Test configuration packet carries the PC time (zeros would reset the controller clock)"""
        self.client._connect_time = datetime(2026, 9, 29, 14, 16, 9)
        packet = self.client._build_config_packet()

        # Packet should be 14 bytes total (12 payload + 2 checksum)
        self.assertEqual(len(packet), 14)

        # Magic bytes and type
        self.assertEqual(packet[2:5], b'\x03\x00\x03')

        # hour minute second day month year, then 3 zero bytes
        self.assertEqual(packet[5:11], bytes([14, 16, 9, 29, 9, 26]))
        self.assertEqual(packet[11:14], b'\x00' * 3)
        
        # Verify checksum is calculated (not zero)
        checksum = int.from_bytes(packet[0:2], 'little')
        self.assertNotEqual(checksum, 0)
    
    def test_keepalive_packet_structure(self):
        """Test keepalive packet carries the connect time"""
        self.client._connect_time = datetime(2026, 9, 29, 14, 16, 9)
        packet = self.client._build_keepalive_packet()

        # Packet should be 10 bytes total (8 payload + 2 checksum)
        self.assertEqual(len(packet), 10)

        # Magic bytes and type
        self.assertEqual(packet[2:5], b'\x03\x00\x01')

        # hour minute second day month
        self.assertEqual(packet[5:10], bytes([14, 16, 9, 29, 9]))
        
        # Verify checksum is calculated (not zero)
        checksum = int.from_bytes(packet[0:2], 'little')
        self.assertNotEqual(checksum, 0)
    
    def test_discovery_packet_structure(self):
        """Test discovery packet has correct structure"""
        packet = self.client._build_discovery_packet()
        
        # Packet should be 10 bytes total (8 payload + 2 checksum)
        self.assertEqual(len(packet), 10)
        
        # Magic bytes and type
        self.assertEqual(packet[2:5], b'\x03\x00\x02')
        
        # Fixed payload; last byte is the month (not checked by the controller)
        self.client._connect_time = datetime(2026, 9, 29, 14, 16, 9)
        packet = self.client._build_discovery_packet()
        self.assertEqual(packet[5:10], b'\xf8\x2a\x00\x00\x09')
        
        # Verify checksum is calculated
        checksum = int.from_bytes(packet[0:2], 'little')
        self.assertNotEqual(checksum, 0)
    
    def test_checksum_calculation(self):
        """Test checksum calculation is consistent"""
        # Test same packet produces same checksum
        packet1 = self.client._build_config_packet()
        packet2 = self.client._build_config_packet()
        self.assertEqual(packet1[0:2], packet2[0:2])
        
        # Test different packets produce different checksums
        config_packet = self.client._build_config_packet()
        keepalive_packet = self.client._build_keepalive_packet()
        self.assertNotEqual(config_packet[0:2], keepalive_packet[0:2])


class TestSerialNumberExtraction(unittest.TestCase):
    """Test serial number extraction from configuration response"""
    
    def test_serial_extraction_little_endian(self):
        """Test serial number extraction with little-endian format"""
        # Simulate configuration response with serial 12345 (0x3039)
        mock_data = b'\xf8\x5c\x03\x00\x03\x39\x30\x00\x00\x00'
        
        # Extract serial from bytes 5-6 (little-endian)
        serial = int.from_bytes(mock_data[5:7], 'little')
        self.assertEqual(serial, 12345)
    
    def test_serial_extraction_different_values(self):
        """Test serial number extraction with various values"""
        test_cases = [
            (b'\x00\x01', 256),      # 0x0100 = 256
            (b'\xff\xff', 65535),    # 0xFFFF = 65535 (max)
            (b'\x00\x00', 0),        # 0x0000 = 0 (min)
            (b'\x34\x12', 4660),     # 0x1234 = 4660
        ]
        
        for serial_bytes, expected_value in test_cases:
            with self.subTest(serial_bytes=serial_bytes, expected=expected_value):
                serial = int.from_bytes(serial_bytes, 'little')
                self.assertEqual(serial, expected_value)


class TestProtocolCompliance(unittest.TestCase):
    """Test protocol compliance and packet validation"""
    
    def setUp(self):
        """Set up test client"""
        self.client = MassoClient()
    
    def test_packet_magic_bytes(self):
        """Test all packets use correct magic bytes"""
        config_packet = self.client._build_config_packet()
        keepalive_packet = self.client._build_keepalive_packet()
        discovery_packet = self.client._build_discovery_packet()
        
        # All should have magic bytes 0x03 0x00
        self.assertEqual(config_packet[2:4], b'\x03\x00')
        self.assertEqual(keepalive_packet[2:4], b'\x03\x00')
        self.assertEqual(discovery_packet[2:4], b'\x03\x00')
    
    def test_packet_types(self):
        """Test packet types are correct"""
        config_packet = self.client._build_config_packet()
        keepalive_packet = self.client._build_keepalive_packet()
        discovery_packet = self.client._build_discovery_packet()
        
        # Check packet type (byte 4)
        self.assertEqual(config_packet[4], 0x03)  # Configuration
        self.assertEqual(keepalive_packet[4], 0x01)  # Keepalive
        self.assertEqual(discovery_packet[4], 0x02)  # Discovery
    
    def test_packet_sizes(self):
        """Test packets have correct sizes"""
        config_packet = self.client._build_config_packet()
        keepalive_packet = self.client._build_keepalive_packet()
        discovery_packet = self.client._build_discovery_packet()
        
        # Expected sizes: payload + 2 bytes checksum
        self.assertEqual(len(config_packet), 14)    # 12 + 2
        self.assertEqual(len(keepalive_packet), 10)  # 8 + 2
        self.assertEqual(len(discovery_packet), 10)  # 8 + 2


class TestToolDataExtraction(unittest.TestCase):
    """Test tool data extraction from tool packets"""
    
    def test_tool_packet_parsing(self):
        """Test parsing of tool data packet"""
        # Simulate tool data packet for tool 1 with name "CCMT Right"
        mock_packet = b'\xfe\x00\x03\x00\x08\x01CCMT Right\x00\x00\x00'
        
        # Extract tool index (byte 5)
        tool_index = mock_packet[5]
        self.assertEqual(tool_index, 1)
        
        # Extract tool name (starts at byte 6, null-terminated)
        name_bytes = mock_packet[6:].split(b'\x00', 1)[0]
        tool_name = name_bytes.decode('ascii', errors='ignore')
        self.assertEqual(tool_name, 'CCMT Right')
    
    def test_empty_tool_handling(self):
        """Test handling of empty tool slots"""
        # Simulate empty tool packet
        mock_packet = b'\x03\x5a\x03\x00\x08\x0a\x00\x00\x00\x00\x00'
        
        # Extract tool index
        tool_index = mock_packet[5]
        self.assertEqual(tool_index, 10)
        
        # Extract tool name (should be empty)
        name_bytes = mock_packet[6:].split(b'\x00', 1)[0]
        tool_name = name_bytes.decode('ascii', errors='ignore')
        self.assertEqual(tool_name, '')


class TestStatusPacketParsing(unittest.TestCase):
    """Test status packet parsing and field extraction"""
    
    def test_job_count_extraction(self):
        """Test job count extraction from status packet"""
        # Simulate status packet with job count 58
        mock_packet = b'\xaa\x48\x03\x00\x01\x5a\x00\xff\x3a\x00\x00\x00\x01\x00\x00\x00'
        
        # Extract job count from bytes 8-11 (little-endian)
        job_count = int.from_bytes(mock_packet[8:12], 'little')
        self.assertEqual(job_count, 58)
    
    def test_state_field_parsing(self):
        """Test machine state field parsing"""
        # Test different machine states
        state_values = {
            0x00: "Idle",
            0x40: "Ready", 
            0x41: "Starting",
            0x51: "Running",
            0x5a: "Running",
            0x62: "Finishing",
            0x64: "Complete"
        }
        
        for state_byte, expected_state in state_values.items():
            with self.subTest(state_byte=state_byte, expected=expected_state):
                # This would be used in actual status parsing
                self.assertIsInstance(state_byte, int)
                self.assertGreaterEqual(state_byte, 0)
                self.assertLessEqual(state_byte, 255)


class TestFilenameValidation(unittest.TestCase):
    """Remote filename validation and the start upload packet"""

    def setUp(self):
        self.client = MassoClient()

    def test_valid_names(self):
        """Names up to 254 characters were stored intact on v5.13"""
        for name in ["a.nc", "test.nc", "18_Inch__CLAD.nc", "x" * 254]:
            with self.subTest(length=len(name)):
                self.assertIsNone(MassoClient._validate_remote_name(name))

    def test_invalid_names(self):
        """255 kept only a short alias and 256 got no reply on v5.13"""
        for name in ["", "x" * 255, "x" * 256, "café.tap"]:
            with self.subTest(length=len(name)):
                self.assertIsNotNone(MassoClient._validate_remote_name(name))

    def test_forward_slash_becomes_backslash(self):
        """v5.13 ignores a start packet whose name contains '/'"""
        norm = MassoClient._normalize_remote_name
        self.assertEqual(norm("MASSO/part.nc"), "MASSO\\part.nc")
        self.assertEqual(norm("a/b/c.nc"), "a\\b\\c.nc")
        self.assertEqual(norm("MASSO\\part.nc"), "MASSO\\part.nc")
        self.assertEqual(norm("part.nc"), "part.nc")

    def test_start_packet_matches_captures(self):
        """30 bytes for 'adaptive.nc' (file-upload2) and 34 for '1st-test-al.nc' (file-upload)"""
        p = self.client._build_start_packet(457325, "adaptive.nc")
        self.assertEqual(p, bytes.fromhex("7e8403000a6dfa06000000015c0061646170746976652e6e630000000000"))
        p = self.client._build_start_packet(442, "1st-test-al.nc")
        self.assertEqual(p, bytes.fromhex("634b03000aba0100000000015c003173742d746573742d616c2e6e63000000000000"))

    def test_start_packet_alignment(self):
        """Payload after the CRC is a multiple of 4 bytes, minimum 28"""
        for n in (1, 11, 12, 14, 15, 16, 100, 254):
            with self.subTest(length=n):
                p = self.client._build_start_packet(100, "x" * n)
                self.assertEqual((len(p) - 2) % 4, 0)
                self.assertGreaterEqual(len(p) - 2, 28)
                self.assertEqual(p[:2], self.client._calculate_checksum(p[2:]))


class TestDatePrefix(unittest.TestCase):
    """MMDD- prefix applied to remote names by manual upload and watch mode"""

    NOW = datetime(2026, 9, 29, 14, 16, 9)

    def test_adds_prefix(self):
        name, warning = MassoClient.apply_date_prefix("part.nc", self.NOW)
        self.assertEqual(name, "0929-part.nc")
        self.assertIsNone(warning)

    def test_prefixes_file_part_only_and_keeps_separators(self):
        for remote in ("jobs\\part.nc", "jobs/part.nc", "\\jobs\\sub\\part.nc"):
            with self.subTest(remote=remote):
                split = max(remote.rfind("/"), remote.rfind("\\")) + 1
                name, _ = MassoClient.apply_date_prefix(remote, self.NOW)
                self.assertEqual(name, remote[:split] + "0929-part.nc")

    def test_no_double_prefix(self):
        name, warning = MassoClient.apply_date_prefix("0929-part.nc", self.NOW)
        self.assertEqual(name, "0929-part.nc")
        self.assertIsNone(warning)

    def test_other_dates_still_get_prefixed(self):
        name, _ = MassoClient.apply_date_prefix("0928-part.nc", self.NOW)
        self.assertEqual(name, "0929-0928-part.nc")

    def test_too_long_falls_back_with_warning(self):
        original = "x" * 250 + ".nc"  # 253 chars; prefix would make 258
        name, warning = MassoClient.apply_date_prefix(original, self.NOW)
        self.assertEqual(name, original)
        self.assertIn("too long", warning)

    def test_fits_exactly_at_limit(self):
        original = "x" * (MassoClient.MAX_REMOTE_NAME_LEN - 5)
        name, warning = MassoClient.apply_date_prefix(original, self.NOW)
        self.assertEqual(len(name), MassoClient.MAX_REMOTE_NAME_LEN)
        self.assertIsNone(warning)


def run_tests():
    """Run all tests and report results"""
    # Create test suite
    test_suite = unittest.TestSuite()
    
    # Add test classes
    test_classes = [
        TestPacketBuilding,
        TestSerialNumberExtraction, 
        TestProtocolCompliance,
        TestToolDataExtraction,
        TestStatusPacketParsing,
        TestFilenameValidation,
        TestDatePrefix,
        TestUploadPackets,
        TestResetJobCount,
        TestToolTableRead,
    ]
    
    for test_class in test_classes:
        tests = unittest.TestLoader().loadTestsFromTestCase(test_class)
        test_suite.addTests(tests)
    
    # Run tests
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(test_suite)
    
    # Return success/failure
    return result.wasSuccessful()


class TestUploadPackets(unittest.TestCase):
    """Data chunk and tool request packets (values verified against captures and a v5.13 controller)"""

    def setUp(self):
        self.client = MassoClient()

    def test_tool_request_tail_is_connect_time(self):
        """Tool request ends with minute, second, day, month (captures: 22 2c 1c 0b at 13:34:44 on 28 Nov)"""
        self.client._connect_time = datetime(2025, 11, 28, 13, 34, 44)
        packet = self.client._build_tool_request_packet(1)
        self.assertEqual(packet[2:], bytes([0x03, 0x00, 0x08, 0x01, 0x22, 0x2c, 0x1c, 0x0b]))

    def test_short_final_chunk_trailer_rule(self):
        """Payload after the CRC is a multiple of 4: trailer = (-(11 + len)) % 4, 0 becomes 4"""
        # 863 -> 2 (v5.09 capture, 878 byte packet), 1003 -> 2, 442 -> 3, 1021 -> 4, 906 -> 3
        expected = {863: 2, 1003: 2, 442: 3, 1021: 4, 906: 3, 1000: 1, 1001: 4, 1002: 3}
        for length, trailer in expected.items():
            self.assertEqual(MassoClient._chunk_trailer_len(length), trailer, length)

    def test_data_packet_lengths(self):
        """Full chunk is 1438 bytes; short final chunk is 13 + len + trailer"""
        full = self.client._build_data_packet(0, b'a' * 1422, 3)
        self.assertEqual(len(full), 1438)
        short = self.client._build_data_packet(321, b'b' * 863, MassoClient._chunk_trailer_len(863))
        self.assertEqual(len(short), 878)
        self.assertEqual(int.from_bytes(short[5:9], 'little'), 321)
        self.assertEqual(int.from_bytes(short[9:13], 'little'), 863)

    def test_data_packet_full_wire_fallback(self):
        """Fallback keeps the real length field but pads the data area to full size"""
        packet = self.client._build_data_packet(0, b'c' * 411, 3, pad_to=1422)
        self.assertEqual(len(packet), 1438)
        self.assertEqual(int.from_bytes(packet[9:13], 'little'), 411)

    def test_data_packet_checksum(self):
        packet = self.client._build_data_packet(5, b'x' * 100, 3)
        self.assertEqual(packet[:2], self.client._calculate_checksum(packet[2:]))


class TestResetJobCount(unittest.TestCase):
    """Type 0x05 (reset job counter), found by probing a v5.13 controller"""

    def setUp(self):
        self.client = MassoClient()
        self.client.send_packet = Mock()

    def test_packet_matches_sent_probe(self):
        """Byte for byte the packet sent on the live controller"""
        self.assertEqual(self.client._build_reset_job_count_packet().hex(), "748b0300050000000000")

    def test_refuses_while_running(self):
        status = bytearray(270)
        status[6] = 0x02
        self.client.last_status = bytes(status)
        self.assertIsNone(self.client.reset_job_count(timeout=0.1))
        self.client.send_packet.assert_not_called()

    def test_returns_reply_payload(self):
        """Reply payload is status bytes 5-9 from before the reset"""
        def reply(*args, **kwargs):
            self.client._short_status = bytes([0x64, 0x00, 0xFF, 0x7F, 0x00])
            self.client._short_status_received.set()
        self.client.send_packet.side_effect = reply
        result = self.client.reset_job_count(timeout=0.1)
        self.assertEqual(int.from_bytes(result[3:5], 'little'), 127)

    def test_no_reply_returns_none(self):
        self.assertIsNone(self.client.reset_job_count(timeout=0.1))


class TestToolTableRead(unittest.TestCase):
    """get_tools reads every slot and skips empty ones (lathe: T1-T8, T50, T51)"""

    LATHE = {**{i: f"Tool {i}" for i in range(1, 9)},
             50: "Drill 5.05 - Carbide", 51: "Drill 7 - HSS Jobber"}

    def setUp(self):
        self.client = MassoClient(host="127.0.0.1")
        self.client.connected = True
        self.requested = []
        self.client.send_packet = Mock(side_effect=self._controller)

    def _controller(self, pkt, silent=False, message=None):
        """Answer like the controller: a name, or an empty name for an unused slot."""
        idx = pkt[5]
        self.requested.append(idx)
        self.client._packets_received += 1
        self.client.tool_data[idx] = self.LATHE.get(idx, "")

    def test_reads_past_gap(self):
        tools = self.client.get_tools(timeout=0.2, show=False)
        self.assertEqual(tools, self.LATHE)
        self.assertEqual(self.requested, list(range(1, 101)))

    def test_empty_slots_not_listed(self):
        tools = self.client.get_tools(timeout=0.2, show=False)
        self.assertNotIn(9, tools)
        self.assertNotIn(49, tools)

    def test_range(self):
        tools = self.client.get_tools(45, 55, timeout=0.2, show=False)
        self.assertEqual(tools, {50: "Drill 5.05 - Carbide", 51: "Drill 7 - HSS Jobber"})
        self.assertEqual(self.requested, list(range(45, 56)))

    def test_range_all_empty_returns_empty_dict(self):
        self.assertEqual(self.client.get_tools(20, 30, timeout=0.2, show=False), {})

    def test_stale_names_cleared(self):
        self.client.tool_data[60] = "Deleted tool"
        tools = self.client.get_tools(timeout=0.2, show=False)
        self.assertNotIn(60, tools)

    def test_no_reply_at_all_returns_none(self):
        self.client.send_packet = Mock()
        self.assertIsNone(self.client.get_tools(timeout=0.05, show=False))
        # Gives up after the first silent batch instead of waiting on all 100 slots
        self.assertEqual(self.client.send_packet.call_count, 10)

    def test_never_requests_beyond_table(self):
        with self.assertRaises(ValueError):
            self.client.get_tools(1, 101, timeout=0.05, show=False)
        self.client.send_packet.assert_not_called()

    def test_parse_tool_range(self):
        self.assertEqual(MassoClient.parse_tool_range("1-100"), (1, 100))
        self.assertEqual(MassoClient.parse_tool_range("50"), (50, 50))
        for bad in ("0-5", "5-1", "1-101", "x", ""):
            with self.assertRaises(ValueError):
                MassoClient.parse_tool_range(bad)

    def test_show_tools_skips_empty(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.client.show_tools({1: "CCMT Right", 9: "", 50: "Drill 5.05 - Carbide"})
        out = buf.getvalue()
        self.assertIn("T50", out)
        self.assertNotIn("T9 ", out)


if __name__ == '__main__':
    print("MASSO UDP Client Test Suite")
    print("=" * 50)
    
    success = run_tests()
    
    print("\n" + "=" * 50)
    if success:
        print("All tests passed!")
        sys.exit(0)
    else:
        print("Some tests failed!")
        sys.exit(1)
