from scripts.run import run_qbox_apollo_fvp_full as runner


def test_login_between_systemd_terminal_sequences():
    text = ("\x1b]104\x1b\\apollo-qvp login: root\r\n"
            "\x1b]3008;start=session\x1b\\root@apollo-qvp:~# "
            "\x1b]0;window title\a")
    assert runner.clean_console_text(text) == "apollo-qvp login: root\nroot@apollo-qvp:~# "


def test_release_private_inputs_can_use_an_already_provisioned_otp(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    otp = inputs / "otp.img"
    otp.write_bytes(bytes(65536))
    args = runner.parse_args(["--release-rse-fw", "--rse-otp", str(otp),
                              "--out-dir", str(tmp_path / "run")])
    assert args.release_rse_fw and not args.qbox_performance_preset
