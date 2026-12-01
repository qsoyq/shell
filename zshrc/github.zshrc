github_auth_refresh() {
  emulate -L zsh
  unsetopt XTRACE

  # Resolve the saved account without letting an inherited token override it.
  local token
  if ! token="$(command env -u GH_TOKEN -u GITHUB_TOKEN -u GH_DEBUG gh auth token --hostname github.com 2>/dev/null)" ||
     [[ -z "$token" ]]; then
    print -u2 -- 'github_auth_refresh: could not read the active github.com credential from gh; environment unchanged.'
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

if [[ -o interactive ]]; then
  github_auth_refresh || :
fi
