""" The programs this launcher knows. Nothing here is read from the tools themselves. """

from dataclasses import dataclass

from launcher import NAME


@dataclass(frozen=True)
class Tool:
    """ One LEAPP.
    megabytes is the size of the Windows x64 download of the 2026.5 releases. It only tells the
    person roughly what to expect: the download reads the real size from the release. """
    id: str
    name: str
    subject: str
    color: str
    megabytes: int
    bundle_ids: tuple

    @property
    def repo(self):
        """ Its GitHub repository. """
        return f"abrignoni/{self.name}"

    @property
    def release_page(self):
        """ Where a person can download it themselves. """
        return f"https://github.com/{self.repo}/releases/latest"


TOOLS = (
    Tool("ileapp", "iLEAPP", "iPhone and iPad", "#FC3E69", 67, ("org.leapps.iLEAPP",)),
    Tool("aleapp", "ALEAPP", "Android", "#8FEA65", 59, ("org.leapps.ALEAPP",)),
    Tool("rleapp", "RLEAPP", "Provider returns", "#FFF475", 47, ("org.leapps.RLEAPP",)),
    Tool("vleapp", "VLEAPP", "Vehicles", "#27CFFC", 35, ("org.leapps.VLEAPP",)),
    Tool("dleapp", "DLEAPP", "Computers", "#CF7BFB", 50, ("org.leapps.DLEAPP",)),
    Tool("gleapp", "GLEAPP", "Images and video", "#FD9B41", 244, ("org.leapp.gleapp.app",)),
)
BY_ID = {tool.id: tool for tool in TOOLS}


@dataclass(frozen=True)
class Itself:
    """ This launcher, for the check for updates. """
    name: str = NAME
    repo: str = "abrignoni/leapp-launcher"
    release_page: str = "https://github.com/abrignoni/leapp-launcher/releases/latest"


ITSELF = Itself()

LAVA_BUNDLE_ID = "org.leapp.lava.app"
LAVA_PAGE = "https://github.com/leapps-org/LAVA-releases/releases/latest"
