"""Shell completion scripts for bash, zsh and fish (stdlib only)."""

from __future__ import annotations

OPTIONS = (
    "--art --opt -o --info --fastfetch-config --config --fps --gap --color --images --pixel-size "
    "--no-color --max-scale --no-eggs --egg --once --greet --draw --new-scene --new-config "
    "--panel --list --doctor --debug --version --completions --man -h --help"
)

BASH = f"""# bash completion for animated-fetch
_animated_fetch() {{
    local cur prev opts
    COMPREPLY=()
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    prev="${{COMP_WORDS[COMP_CWORD-1]}}"
    opts="{OPTIONS}"
    case "$prev" in
        --art) COMPREPLY=( $(compgen -W "mug water-tank" -- "$cur") ); return 0 ;;
        --opt|-o) COMPREPLY=( $(compgen -W "view=side view=angled view=top logo=python logo=none steam=alpha steam=true steam=false" -- "$cur") ); return 0 ;;
        --color) COMPREPLY=( $(compgen -W "auto truecolor 256" -- "$cur") ); return 0 ;;
        --images) COMPREPLY=( $(compgen -W "off auto kitty" -- "$cur") ); return 0 ;;
        --pixel-size) COMPREPLY=( $(compgen -W "0 1 2 3 4" -- "$cur") ); return 0 ;;
        --completions) COMPREPLY=( $(compgen -W "bash zsh fish" -- "$cur") ); return 0 ;;
        --info|--config|--fastfetch-config|--new-config|--draw|--new-scene|--panel) return 0 ;;
    esac
    COMPREPLY=( $(compgen -W "$opts" -- "$cur") )
    return 0
}}
complete -F _animated_fetch animated-fetch
"""

ZSH = """#compdef animated-fetch
# completion options: --art --panel --opt --info --list
_animated_fetch() {
    _arguments \\
        '--art[scene name, media path or cmd:command]:art:' \\
        '(-o --opt)'{-o,--opt}'[art option KEY=VALUE]:option:' \\
        '--panel[override any panel option PANEL.KEY=VALUE]:override:' \\
        '--info[custom info command]:command:' \\
        '--fastfetch-config[fastfetch config path]:path:_files' \\
        '--config[TOML config path]:path:_files' \\
        '--fps[frames per second]:fps:' \\
        '--gap[columns between art and info]:gap:' \\
        '--color[color mode]:mode:(auto truecolor 256)' \\
        '--images[draw real images]:mode:(off auto kitty)' \\
        '--pixel-size[draw the art in blocks of this size]:columns:(0 1 2 3 4)' \\
        '--no-color[strip all colors]' \\
        '--max-scale[cap the art zoom]:scale:' \\
        '--no-eggs[disable easter eggs]' \\
        '--egg[force an easter-egg scene]:scene:' \\
        '--once[draw one frame and exit]' \\
        '--greet[play briefly at shell startup]::seconds:' \\
        '--draw[draw your own animation in the browser]:name:' \\
        '--new-scene[create a starter scene]:name:' \\
        '--new-config[write a starter config]:path:_files' \\
        '--list[list scenes and logos]' \\
        '--doctor[report backends and config]' \\
        '--completions[print a completion script]:shell:(bash zsh fish)' \\
        '--man[print the man page]' \\
        '--debug[show plugin errors]' \\
        '--version[print the version]' \\
        '*:argument:'
}
compdef _animated_fetch animated-fetch
"""

FISH = f"""# fish completion for animated-fetch
# options: {OPTIONS}
complete -c animated-fetch -l art -d 'Scene name, media path or cmd:command' -r
complete -c animated-fetch -s o -l opt -d 'Art option KEY=VALUE' -r
complete -c animated-fetch -l panel -d 'Override a panel option PANEL.KEY=VALUE' -r
complete -c animated-fetch -l info -d 'Use this command output instead of fetch' -r
complete -c animated-fetch -l fastfetch-config -d 'fastfetch config path' -r
complete -c animated-fetch -l config -d 'TOML config path' -r
complete -c animated-fetch -l fps -d 'Frames per second' -r
complete -c animated-fetch -l gap -d 'Gap between art and info' -r
complete -c animated-fetch -l color -d 'Color mode' -xa 'auto truecolor 256'
complete -c animated-fetch -l images -d 'Draw real images' -xa 'off auto kitty'
complete -c animated-fetch -l pixel-size -d 'Draw the art in blocks of this size' -xa '0 1 2 3 4'
complete -c animated-fetch -l no-color -d 'Strip all colors'
complete -c animated-fetch -l max-scale -d 'Cap the art zoom' -r
complete -c animated-fetch -l no-eggs -d 'Disable easter eggs'
complete -c animated-fetch -l egg -d 'Force an easter-egg scene' -r
complete -c animated-fetch -l once -d 'Draw one frame and exit'
complete -c animated-fetch -l greet -d 'Play briefly at shell startup'
complete -c animated-fetch -l draw -d 'Draw your own animation in the browser' -r
complete -c animated-fetch -l new-scene -d 'Create a starter scene' -r
complete -c animated-fetch -l new-config -d 'Write a starter config' -r
complete -c animated-fetch -l list -d 'List scenes and logos'
complete -c animated-fetch -l doctor -d 'Report backends and config'
complete -c animated-fetch -l completions -d 'Print a completion script' -xa 'bash zsh fish'
complete -c animated-fetch -l man -d 'Print the man page'
complete -c animated-fetch -l debug -d 'Show plugin errors'
complete -c animated-fetch -l version -d 'Print the version'
"""


def completion_script(shell: str) -> str:
    if shell == "bash":
        return BASH
    if shell == "zsh":
        return ZSH
    if shell == "fish":
        return FISH
    raise ValueError(f"unsupported shell {shell!r}; choose bash, zsh or fish")
