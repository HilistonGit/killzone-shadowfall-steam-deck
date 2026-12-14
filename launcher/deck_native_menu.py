"""Generate per-profile loose menus from the player's copy of Killzone."""
from pathlib import Path
import re

SIZES = {'540p': '960×540', '720p': '1280×720', '800p': '1280×800'}
BASE = 'interface/menu/view/'


def prepare(game, folder, resolution, migrate):
    source = Path(game) / BASE
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    display = (source / 'settings/displaysettings.gum').read_text(encoding='utf-8')
    anchor = '<!-- 30 FPS Lock -->'
    if display.count(anchor) != 1:
        raise ValueError('Unsupported displaysettings.gum')
    template = display.split(anchor)[1].split('</listitem>')[0] + '</listitem>'
    blocks = []
    actions = ["""
    local function DeckRequest(name)
        gMenu:OpenWebBrowser("https://kzsf.invalid/local-setting/" .. name)
    end
"""]
    choices = (
        ('resolution', 'Разрешение', 'Внутреннее разрешение рендера', SIZES,
         resolution if resolution in SIZES else '720p', ''),
        ('upscaler', 'Масштабирование', 'Алгоритм масштабирования',
         {'off': 'Выкл.', 'fsr1': 'AMD FSR 1', 'fsr3': 'AMD FSR 3.1'}, 'off', 'scale_'),
        ('lod', 'Дальность детализации', 'Дальность отрисовки детальных моделей',
         {str(v): f'{v}%' for v in range(50, 101, 10)}, '50', 'lod_'),
    )
    for setting, title, description, options, default, prefix in choices:
        saved = folder / setting
        selected = saved.read_text(encoding='utf-8').strip() if saved.is_file() else default
        if selected not in options:
            selected = default
        handler = 'OnChangeDeck' + setting.capitalize()
        block = template.replace('30fpslock', 'deck_' + setting)
        block = re.sub(r' visible="@data\{settings\{display/show_deck_' + setting + r'/bool\(\)\}\}"', '', block)
        block = block.replace('@key{menu_setting_display_deck_' + setting + '}', title)
        block = block.replace('@key{menu_setting_display_deck_' + setting + '_desc}', description)
        items = ''.join(
            f'<selectviewitem class="settings" width="560" value="{key}" no_cursor_support="true">'
            f'<text class="settings" align="center" valign="middle">{label}</text></selectviewitem>'
            for key, label in options.items())
        block = re.sub(r'<selectviewitem\b.*?</selectview>', items + '</selectview>', block, flags=re.S)
        block = block.replace('@data{settings{display/deck_' + setting + '/text()}}', selected)
        block = block.replace('OnChangedeck_' + setting, handler)
        blocks.append(block)
        valid = ', '.join(f'["{key}"]=true' for key in options)
        actions.append(f"""
    local deck{setting} = "{selected}"
    local deck{setting}Options = {{{valid}}}
    function {handler}(inEvent)
        local value = inEvent:GetSender():GetValue()
        if value == deck{setting} or not deck{setting}Options[value] then return end
        deck{setting} = value
        DeckRequest("{prefix}" .. value)
    end
""")
    blocks.append('''<listitem id="lsi_deck_exit" class="settings" width="1080" height="130"
        onaccept="script(displaysettingscript,OnDeckExit)">
        <panel class="box_bg" height="120"/>
        <text class="button_caption_large" x="20" y="20">Выход из игры</text>
    </listitem>''')
    actions.append('function OnDeckExit() DeckRequest("exit") end')
    display = display.replace(anchor, '\n'.join(blocks) + '\n' + anchor).replace(
        'function OnChange30fpslock(', '\n'.join(actions) + '\n\tfunction OnChange30fpslock(')
    (folder / 'displaysettings.gum').write_text(display, encoding='utf-8')
    for name, focus in [('mainmenu','OnFocusCampaignTab(inEvent)'), ('mainmenu_continue','OnTabChanged( inEvent )'), ('mainmenu_start','ResetPage()')]:
        path = folder/(name+'.gum')
        if migrate:
            body = (source/path.name).read_text(encoding='utf-8')
            anchor = 'function '+focus
            if body.count(anchor) != 1:
                raise ValueError(f'Unsupported {name}')
            code = ('\n\t\tif not deckLockInitialized then\n\t\t\tdeckLockInitialized = true\n'
                    '\t\t\tgPlayerProfile:Set30FPSLock(true)\n\t\t\tgPlayerProfile:SavePlayerProfile()\n\t\tend')
            path.write_text(body.replace(anchor, 'local deckLockInitialized = false\n\t'+anchor+code), encoding='utf-8')
        else:
            path.unlink(missing_ok=True)
