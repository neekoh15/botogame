main_expedition_planet = 'https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=overview&cp=33648495'

galaxy_view = 'https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=galaxy'
fleet_dispath = 'https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=fleetdispatch'
fleet_movements = 'https://s266-es.ogame.gameforge.com/game/index.php?page=ingame&component=movement'

send_discoveries_button_xpath = '//*[@id="discoverSystemBtn"]'
send_discoveries_button_html = '''<div id="discoverSystemBtn" class="btn_blue tooltip discoverSystemLink btn_system_action" onclick="sendSystemDiscoveryMission()" data-tooltip-title="Iniciar una misión de exploración a todas las posiciones posibles.">
                            <div></div>&nbsp;Descubrimientos
                        </div>'''

change_galaxy_system_button_xpath = '//*[@id="galaxyHeader"]/form/span[6]'
change_galaxy_system_button_html = '''<span class="galaxy_icons next ipiHintable" onclick="submitOnKey('ArrowRight');" data-ipi-hint="ipiGalaxySwitchGalaxy"></span>'''

available_expeditions_xpath = '//*[@id="inhalt"]/div[3]/span[3]'
available_expeditions_html = '''<span class="expSlots">
                Expediciones: <span class="current">6</span> / <span class="all">6</span>
            </span>'''

available_fleets_xpath = '//*[@id="inhalt"]/div[3]/span[2]'
available_fleets_html = '''<span class="fleetSlots">
                Flotas: <span class="current">13</span> / <span class="all">13</span>
            </span>'''

class GameManager:
    def __init__(self, game_page):
        self.game = game_page
        ...

async def check_for_fleets(game_page):

    total_fleets_availables = None
    total_expeditions_availables = None
    
    # Go to fleet movement's page
    # 
    await game_page.goto(fleet_movements)
    
    # check for available expediditions
    total_expeditions_availables = ...
    # check for left fleet spaces
    total_fleets_availables = ...
    
    return {
        'expedition_slots': total_expeditions_availables,
        'free_slots': total_fleets_availables
    } 


async def send_expeditions_fleets(game_page, expedition_slots):
    await game_page.goto(main_expedition_planet)

    await game_page.goto(fleet_dispath)

    for i in range(expedition_slots):
        ...
    pass

async def send_discoveries_fleets(game_page):
    
    # go to galaxy view
    await game_page.goto(galaxy_view)

    # click on 'send discoveries button'
    await game_page.click(send_discoveries_button_xpath)

    # check if after sending the discoveries fleet we still have available spaces (this means we exhausted all destination fleet posible for this system)
    await check_for_fleets()
    
    # if we still have available spaces, we must change the galaxy system we currently are in
    game_page.click(change_galaxy_system_button_xpath)
    pass
