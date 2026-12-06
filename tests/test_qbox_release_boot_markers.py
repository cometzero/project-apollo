from scripts.run import run_qbox_apollo_fvp_full as runner


def test_login_between_systemd_terminal_sequences():
    text = ("\x1b]104\x1b\\apollo-qvp login: root\r\n"
            "\x1b]3008;start=session\x1b\\root@apollo-qvp:~# "
            "\x1b]0;window title\a")
    assert runner.clean_console_text(text) == "apollo-qvp login: root\nroot@apollo-qvp:~# "
