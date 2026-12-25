# PATH, lowest precedence first: fish_add_path prepends, and skips a directory
# that does not exist, so a machine without libpq just goes without.
# --path edits PATH itself. Without it, fish_add_path writes the universal
# fish_user_paths, which lands in fish_variables — machine state, not config.
fish_add_path --path /usr/local/bin /usr/local/sbin
if test -x /opt/homebrew/bin/brew
    /opt/homebrew/bin/brew shellenv fish | source
end
# libpq is keg-only, so Homebrew does not link psql into its bin.
fish_add_path --path /opt/homebrew/opt/libpq/bin

# ASDF configuration code
if test -z "$ASDF_DATA_DIR"
    set _asdf_shims "$HOME/.asdf/shims"
else
    set _asdf_shims "$ASDF_DATA_DIR/shims"
end

# Do not use fish_add_path (added in Fish 3.2) because it
# potentially changes the order of items in PATH
if not contains $_asdf_shims $PATH
    set -gx --prepend PATH $_asdf_shims
end
set --erase _asdf_shims

fish_add_path --path $HOME/.local/bin

# Keep commands that carry a secret out of fish_history, a plain-text file
# that every home-folder backup copies. Defining this function turns off
# fish's own rule that skips a command starting with a space, so the first
# check restores it. A false positive costs one command in history; a miss
# keeps the secret on disk for years.
function fish_should_add_to_history
    string match -qr '^\s' -- $argv; and return 1
    # An assignment whose name holds a secret word: PGPASSWORD=,
    # GITHUB_TOKEN=, STRIPE_KEY=, and ?access_token= or &key= in a URL.
    string match -qir '\w*(password|passwd|token|secret|key)\w*=' -- $argv; and return 1
    # The same names set the fish way: set -gx GITHUB_TOKEN ...
    string match -qir '\bset\s+(-\S+\s+)*\w*(password|passwd|token|secret|key)\w*\s+\S' -- $argv; and return 1
    # A flag that takes the secret as its next word: --access-token abc,
    # --apikey abc. The class leaves out =, so --grep=token is not a match.
    string match -qir -- '--[\w-]*(password|passwd|token|secret|key)\s' $argv; and return 1
    # An HTTP auth header, and curl's -u user:password, where either side
    # may be empty: an API key often goes in as the user name alone.
    string match -qir '\b(authorization:|bearer\s)' -- $argv; and return 1
    string match -qr '\s-u\s*\S*:' -- $argv; and return 1
    # A password between the user name and the @ in a URL. Redis leaves the
    # user name empty.
    string match -qr '://[^/\s:@]*:[^/\s@]+@' -- $argv; and return 1
    return 0
end

# Opt out of CLI telemetry for every tool that honors the DO_NOT_TRACK
# convention, such as the Render CLI.
set -gx DO_NOT_TRACK 1

# Claude Code reads DO_NOT_TRACK as DISABLE_TELEMETRY, which also stops its
# feature-flag fetch and hides flag-gated features such as the "You should
# know" mod. Clear it for Claude Code alone. zsh/zshenv does the same.
function claude --wraps claude
    env -u DO_NOT_TRACK claude $argv
end

# Secrets and machine-only settings. This file sits outside the repo, so
# nothing in it can be committed by accident.
if test -f $__fish_config_dir/local.fish
    source $__fish_config_dir/local.fish
end
