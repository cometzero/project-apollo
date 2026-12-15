# SPDX-License-Identifier: MIT

from oeqa.core.decorator.depends import OETestDepends
from oeqa.runtime.case import OERuntimeTestCase


class ApolloEfiBootTest(OERuntimeTestCase):
    @OETestDepends(["test_60_linux_connectivity.LinuxConnectivityTest.test_ssh"])
    def test_efi_root(self):
        status, output = self.target.run(
            "test -d /sys/firmware/efi && "
            "findmnt -n -M / -t ext4 -O rw -o PARTUUID && "
            "cat /proc/cmdline"
        )
        self.assertEqual(status, 0, output)
        uuid, cmdline = output.strip().splitlines()
        self.assertIn("root=PARTUUID=" + uuid, cmdline.split())
