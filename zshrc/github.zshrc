github_auth_refresh() {
  emulate -L zsh
  unsetopt XTRACE

  if [[ ${parameters[GH_TOKEN]-} == *readonly* ||
        ${parameters[GITHUB_TOKEN]-} == *readonly* ]]; then
    print -u2 -- 'github_auth_refresh: token variables are read-only; environment unchanged.'
    return 1
  fi

  local token
  if ! token="$(command perl -MPOSIX=setpgid -e '
    my $credential_pid = fork();
    defined $credential_pid or exit 1;
    if ($credential_pid == 0) {
      setpgid(0, 0) == 0 or exit 1;
      exec @ARGV;
      exit 127;
    }
    $SIG{ALRM} = sub {
      kill "KILL", -$credential_pid;
      kill "KILL", $credential_pid;
      waitpid($credential_pid, 0);
      exit 124;
    };
    alarm 3;
    waitpid($credential_pid, 0);
    my $result = $?;
    alarm 0;
    kill "KILL", -$credential_pid;
    exit(($result & 127) ? 128 + ($result & 127) : $result >> 8);
  ' -- env -u GH_TOKEN -u GITHUB_TOKEN -u GH_DEBUG GH_PROMPT_DISABLED=1 \
    gh auth token --hostname github.com </dev/null 2>/dev/null)" ||
     [[ -z "$token" ]]; then
    print -u2 -- 'github_auth_refresh: credential lookup failed or exceeded 3 seconds; environment unchanged.'
    return 1
  fi

  unset GH_TOKEN || return 1
  export GITHUB_TOKEN="$token"
}

with_gh_token() (
  set +x
  if (( $# == 0 )); then
    print -u2 -- 'Usage: with_gh_token <command> [args...]'
    exit 2
  fi
  github_auth_refresh || exit 1
  "$@"
)
