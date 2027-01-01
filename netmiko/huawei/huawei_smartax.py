import re
import time
from typing import NoReturn, Optional

from netmiko import log
from netmiko.cisco_base_connection import CiscoBaseConnection
from netmiko.exceptions import NetmikoAuthenticationException


class HuaweiSmartAXSSH(CiscoBaseConnection):
    """Supports Huawei SmartAX and OLT."""

    prompt_pattern = r"[>$]"

    def telnet_login(
        self,
        pri_prompt_terminator: str = r"\#\s*$",
        alt_prompt_terminator: str = r">\s*$",
        username_pattern: str = (
            r"(?:^|[\r\n> \t])(?:user|username|login|user name)[ \t]*:[ \t]*\Z"
        ),
        pwd_pattern: str = r"assword[ \t]*:[ \t]*\Z",
        delay_factor: float = 1.0,
        max_loops: int = 20,
    ) -> str:
        """Telnet login for Huawei SmartAX/OLT."""
        delay_factor = self.select_delay_factor(delay_factor)

        if delay_factor < 1:
            if not self._legacy_mode and self.fast_cli:
                delay_factor = 1

        buffer = ""
        return_msg = ""
        password_sent = False

        def _has_prompt(text: str) -> bool:
            if not (
                re.search(pri_prompt_terminator, text) or re.search(alt_prompt_terminator, text)
            ):
                return False
            last_line = text.rstrip().rsplit("\n", 1)[-1].strip()
            if not last_line or set(last_line) <= {"#", "=", "-", "*", ">", "<"}:
                return False
            if last_line.startswith("#") and last_line.endswith("#"):
                return False
            return True

        def _fail_login() -> NoReturn:
            if self.remote_conn is not None:
                self.remote_conn.close()
            raise NetmikoAuthenticationException(f"Login failed: {self.host}")

        def _read_after_write(sleep_factor: float) -> None:
            nonlocal buffer, return_msg
            time.sleep(sleep_factor * delay_factor)
            output = self.read_channel()
            return_msg += output
            buffer = output

        def _prompt_or_ack_yes_no() -> bool:
            if _has_prompt(buffer):
                return True
            # Huawei OLT may show a post-login YES/NO banner before the prompt.
            # Answer it here because establish_connection() discards telnet_login()'s
            # return value before calling session_preparation().
            if password_sent and re.search(r"YES.NO", buffer):
                self.write_channel(f"yes{self.TELNET_RETURN}")
                _read_after_write(0.5)
                return _has_prompt(buffer)
            return False

        def _confirm_quiet_if_post_login() -> bool:
            """Return True if more banner data arrived (not an interactive re-prompt)."""
            nonlocal buffer, return_msg
            if not password_sent:
                return False
            time.sleep(0.5 * delay_factor)
            extra = self.read_channel()
            if extra:
                return_msg += extra
                buffer += extra
                return True
            return False

        time.sleep(1 * delay_factor)

        outer_loops = 3
        inner_loops = max(1, int(max_loops / outer_loops))
        i = 1
        for outer in range(outer_loops):
            while i <= inner_loops:
                try:
                    output = self.read_channel()
                    return_msg += output
                    buffer += output

                    # Check for an active CLI prompt first so banner text on an
                    # authenticated session cannot echo credentials.
                    if _prompt_or_ack_yes_no():
                        return return_msg

                    skip_pwd = False
                    # Search for username pattern / send username
                    if re.search(username_pattern, buffer, flags=re.I) and not re.search(
                        r"\blast\s+login[ \t]*:[ \t]*\Z", buffer, flags=re.I
                    ):
                        if _confirm_quiet_if_post_login():
                            skip_pwd = True
                        else:
                            self.write_channel(self.username + "\r")
                            password_sent = False
                            _read_after_write(1.0)

                    # Search for password pattern / send password
                    if not skip_pwd and re.search(pwd_pattern, buffer, flags=re.I):
                        if not _confirm_quiet_if_post_login():
                            if not isinstance(self.password, str):
                                _fail_login()
                            self.write_channel(self.password + "\r")
                            password_sent = True
                            _read_after_write(0.5)

                    if _prompt_or_ack_yes_no():
                        return return_msg

                    time.sleep(0.5 * delay_factor)
                    i += 1

                except EOFError:
                    _fail_login()

            if outer < outer_loops - 1:
                self.write_channel(self.TELNET_RETURN)
                time.sleep(0.5 * delay_factor)
            i = 1

        # Last try to see if we already logged in
        self.write_channel(self.TELNET_RETURN)
        time.sleep(0.5 * delay_factor)
        try:
            output = self.read_channel()
            return_msg += output
            buffer += output
            if _prompt_or_ack_yes_no():
                return return_msg
        except EOFError:
            _fail_login()

        _fail_login()

    def session_preparation(self) -> None:
        """Prepare the session after the connection has been established."""
        self.ansi_escape_codes = True

        data = self._test_channel_read(pattern=f"YES.NO|{self.prompt_pattern}")
        # Huawei OLT might put a post-login banner that requires 'yes' to be sent.
        if re.search(r"YES.NO", data):
            self.write_channel(f"yes{self.RETURN}")
            self._test_channel_read(pattern=self.prompt_pattern)

        self.set_base_prompt()
        self._disable_smart_interaction()
        self._disable_infoswitch_cli()
        self.disable_paging()

    def strip_ansi_escape_codes(self, string_buffer: str) -> str:
        """
        Huawei does a strange thing where they add a space and then add ESC[1D
        to move the cursor to the left one.
        The extra space is problematic.
        """
        code_cursor_left = chr(27) + r"\[\d+D"
        output = string_buffer
        pattern = rf" {code_cursor_left}"
        output = re.sub(pattern, "", output)

        log.debug("Stripping ANSI escape codes")
        log.debug(f"new_output = {output}")
        log.debug(f"repr = {repr(output)}")
        return super().strip_ansi_escape_codes(output)

    def _enter_mmi_mode(self, command: str = "mmi-mode enable") -> None:
        """SmartAX enters a faster mode for machine to machine interactions."""
        priv_escalation_enable = False
        priv_escalation_config = False
        # mmi-mode requires config mode
        if not self.check_enable_mode():
            self.enable()
            priv_escalation_enable = True
        if not self.check_config_mode():
            self.config_mode()
            priv_escalation_config = True
        pattern = re.escape(self.base_prompt)
        self._send_command_str(command, expect_string=rf"{pattern}\(config\)#")
        if priv_escalation_config:
            self.exit_config_mode()
        if priv_escalation_enable:
            self.exit_enable_mode()

    def _disable_mmi_mode(self, command: str = "mmi-mode disable") -> None:
        """SmartAX exits a faster mode for machine to machine interactions."""
        priv_escalation_enable = False
        priv_escalation_config = False
        # mmi-mode requires config mode
        if not self.check_enable_mode():
            self.enable()
            priv_escalation_enable = True
        if not self.check_config_mode():
            self.check_config_mode()
            priv_escalation_config = True
        pattern = re.escape(self.base_prompt)
        self._send_command_str(command, expect_string=rf"{pattern}(config)#")
        if priv_escalation_config:
            self.exit_config_mode()
        if priv_escalation_enable:
            self.exit_enable_mode()

    def _disable_infoswitch_cli(self, command: str = "infoswitch cli OFF") -> None:
        """SmartAX sends debugging output to the terminal by default--disable this."""
        priv_escalation = False
        # infoswitch cli OFF requires enable mode
        if not self.check_enable_mode():
            self.enable()
            priv_escalation = True
        pattern = re.escape(self.base_prompt)
        self._send_command_str(command, expect_string=rf"{pattern}#")
        if priv_escalation:
            self.exit_enable_mode()

    def _disable_smart_interaction(
        self, command: str = "undo smart", delay_factor: float = 1.0
    ) -> None:
        """Disables the { <cr> } prompt to avoid having to sent a 2nd return after each command"""
        delay_factor = self.select_delay_factor(delay_factor)
        time.sleep(delay_factor * 0.1)
        self.clear_buffer()
        command = self.normalize_cmd(command)
        log.debug("In disable_smart_interaction")
        log.debug(f"Command: {command}")
        self.write_channel(command)
        if self.global_cmd_verify is not False:
            output = self.read_until_pattern(pattern=re.escape(command.strip()))
            output = self.read_until_prompt(read_entire_line=True)
        else:
            output = self.read_until_prompt(read_entire_line=True)
        log.debug(f"{output}")
        log.debug("Exiting disable_smart_interaction")

    def disable_paging(
        self,
        command: str = "scroll",
        delay_factor: Optional[float] = None,
        cmd_verify: bool = True,
        pattern: Optional[str] = None,
    ) -> str:
        return super().disable_paging(
            command=command,
            delay_factor=delay_factor,
            cmd_verify=cmd_verify,
            pattern=pattern,
        )

    def config_mode(
        self, config_command: str = "config", pattern: str = r"\)#", re_flags: int = 0
    ) -> str:
        return super().config_mode(
            config_command=config_command, pattern=pattern, re_flags=re_flags
        )

    def check_config_mode(
        self,
        check_string: str = "\\)#",
        pattern: str = "[#>]",
        force_regex: bool = True,
    ) -> bool:
        return super().check_config_mode(
            check_string=check_string, pattern=pattern, force_regex=force_regex
        )

    def exit_config_mode(self, exit_config: str = "return", pattern: str = r"#.*") -> str:
        return super().exit_config_mode(exit_config=exit_config, pattern=pattern)

    def check_enable_mode(self, check_string: str = "#") -> bool:
        return super().check_enable_mode(check_string=check_string)

    def enable(
        self,
        cmd: str = "enable",
        pattern: str = "",
        enable_pattern: Optional[str] = None,
        check_state: bool = True,
        re_flags: int = re.IGNORECASE,
    ) -> str:
        return super().enable(
            cmd=cmd,
            pattern=pattern,
            enable_pattern=enable_pattern,
            check_state=check_state,
            re_flags=re_flags,
        )

    def set_base_prompt(
        self,
        pri_prompt_terminator: str = ">",
        alt_prompt_terminator: str = "#",
        delay_factor: float = 1.0,
        pattern: Optional[str] = None,
    ) -> str:
        return super().set_base_prompt(
            pri_prompt_terminator=pri_prompt_terminator,
            alt_prompt_terminator=alt_prompt_terminator,
            delay_factor=delay_factor,
            pattern=pattern,
        )

    def save_config(
        self, cmd: str = "save", confirm: bool = False, confirm_response: str = ""
    ) -> str:
        """Save Config for HuaweiSSH"""
        return super().save_config(cmd=cmd, confirm=confirm, confirm_response=confirm_response)

    def cleanup(self, command: str = "quit") -> None:
        """Gracefully exit the SSH session."""
        super().cleanup(command=command)
        timeout: int = 30
        start_time = time.time()
        output: str = ""
        # If after 30 seconds the device hasn't logged out, force it
        while time.time() - start_time < timeout:
            # Check if SSH session is even alive
            if not self.is_alive():
                return
            output += self.read_channel()
            if "Are you sure to log out? (y/n)[n]:" in output:
                self.write_channel("y" + self.RETURN)
                output = ""
            elif "Configuration console exit, please retry to log on" in output:
                return
            time.sleep(0.01)
        raise ValueError("Failed to log out of the device")


class HuaweiSmartAXSSHMMI(HuaweiSmartAXSSH):
    def session_preparation(self) -> None:
        super().session_preparation()
        self._enter_mmi_mode()
