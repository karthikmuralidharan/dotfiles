fish_add_path /opt/homebrew/bin
fish_add_path /opt/homebrew/sbin
fish_add_path ~/bin
fish_add_path ~/.orbstack/bin
fish_add_path ~/go/bin

# GPG
set -gx GPG_TTY (tty)

# Starship
source (/opt/homebrew/bin/starship init fish --print-full-init | psub)

# Aliases
source ~/.config/fish/config_aliases.fish
source ~/.config/fish/config_secrets.fish
source ~/.config/fish/config_asdf.fish

# Claude Code (Bedrock via SSO)
set -gx AWS_PROFILE claude-code
set -gx AWS_REGION us-east-1
set -gx CLAUDE_CODE_USE_BEDROCK 1
set -gx ANTHROPIC_MODEL "us.anthropic.claude-sonnet-5"
set -gx ANTHROPIC_SMALL_FAST_MODEL "us.anthropic.claude-haiku-4-5-20251001-v1:0"

# Pi coding agent (Bedrock models via Tailscale Aperture gateway)
# Requires: connected to the tailnet; Aperture injects real AWS creds server-side,
# so pi just needs to skip its own SigV4 signing (dummy creds) and use HTTP/1.1.
set -gx AWS_BEDROCK_SKIP_AUTH 1
set -gx AWS_BEDROCK_FORCE_HTTP1 1

# Created by `pipx` on 2024-10-19 07:36:25
set PATH $PATH /Users/karthik.muralidharan/.local/bin

# Added by LM Studio CLI (lms)
set -gx PATH $PATH /Users/karthik.muralidharan/.cache/lm-studio/bin
