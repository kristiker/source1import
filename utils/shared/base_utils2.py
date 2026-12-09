
from contextlib import suppress
from pathlib import Path
from enum import Enum
import fnmatch
import subprocess
from types import GeneratorType
from typing import Any, Callable, Iterable, Optional
try:
    from keyvalues1 import KV
except ImportError:
    from shared.keyvalues1 import KV
import keyvalues3 as kv3

KV3_FORMAT_SOURCE1IMPORTED = kv3.Format("source1imported", kv3.FORMAT_GENERIC.version)

def write_kv3(value, path: Path, format: kv3.Format = KV3_FORMAT_SOURCE1IMPORTED):
    """Write a KV3 text file. Accepts a dict, a dataclass, or any other kv3 value."""
    kv3.write(value, str(path), format=format)

import argparse
arg_parser = argparse.ArgumentParser(usage = "-i <s1gameinfodir> -e <s2 mod>")
arg_parser.add_argument("-i", "--src1gameinfodir", "-src1gameinfodir", help="An absolute path to S1 mod gameinfo.txt.")
arg_parser.add_argument("-e", "-o", "--game", "-game", help="Name or full path to the S2 mod/addon to import into (ie. left4dead2_source2 or C:/../ep2).")
arg_parser.add_argument("-b", "--branch", type=str, help="The engine branch belonging to this mod/addon (ie. hlvr or steamvr).")
arg_parser.add_argument("--filter", help="Apply a substring filter to the import filelist")

args_known, args_unknown = arg_parser.parse_known_args()

'-src1gameinfodir "D:/Games/steamapps/common/Half-Life Alyx/game/csgo" -game hlvr_addons/csgo'

class KVUtilFile(KV):
    @classmethod
    def RemapTable(cls):
        cls.path = EXPORT_CONTENT / "source1import_name_remap_table.txt"
        keyName = "name_remap_table"

        def remap(self, extType: str, s1Name: str, s2Remap: str):
            # Remap. Don't remap and WARN if already remapped.
            if not isinstance(self.get(extType), dict):
                self[extType] = {}

            exist = self[extType].setdefault(s1Name, s2Remap)
            if exist != s2Remap:
                WARN(f"Remap entry for '{s1Name}' -> '{s2Remap}' conflicts with existing value of '{exist}' (ignoring)")

        cls.remap = remap
        rv = cls(keyName, dict())
        if cls.path.is_file():
            rv.update(cls.FromFile(cls.path, case_sensitive=True))
        return rv

    def save(self):
        return super().save(self.path, quoteKeys=True)


from enum import Enum, unique, auto
from functools import total_ordering

@total_ordering
class eS2Game(Enum):
    "known moddable source2 games"
    steamvr = "steamvr"
    hlvr = "hlvr"
    sbox = "sbox"
    adj = "adj"
    dota2 = "dota2"
    cs2 = "cs2"
    def __lt__(self, other):
        if self.__class__ is other.__class__:
            return self._positions[self] < self._positions[other]
        return NotImplemented
eS2Game._positions = {x: i for i, x in enumerate(eS2Game)}

@unique
class eEngineUtils(Enum):
    def _generate_next_value_(name: str, *_) -> str:
        return name+".exe"
    def full_path(self) -> Path:
        return BIN / "win64" / self.value
    def avaliable(self):
        if BIN is None:
            return False
        return self.full_path().is_file()
    
    def __call__(self, args: list[str] = []) -> Optional[subprocess.CompletedProcess]:
        if self.avaliable():
            #os.system(f'"{self.full_path}" {" ".join(args)}')
            return subprocess.run(
                args,
                executable=self.full_path(),
                #shell=True,
                stdout=subprocess.PIPE,
                creationflags= subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
            )

    dmxconvert = auto()
    resourcecompiler = auto()
    resourcecopy = auto()
    vpk = auto()

class eEngineFolder(Enum):
    "Source 2 main folders relative to root"
    ROOT = Path()
    CONTENTROOT = Path("content")
    GAMEROOT = Path("game")
    SRC = Path("src")
    BIN = GAMEROOT / "bin"
    CORE_GAME = GAMEROOT / "core"
    @classmethod
    def update_root(__class__, s2_root = None):
        "Update ROOT, as well as paths deriving from it (GAMEROOT, CONTENTROOT, SRC...)"
        for folder in __class__:
            if s2_root is None:
                globals()[folder.name] = None
                continue
            globals()[folder.name] = s2_root / folder.value

eEngineFolder.update_root(None)  # Add ROOT, CONTENTROOT, CORE_GAME... to globals() as None
IMPORT_CONTENT: Path = None
IMPORT_GAME: Path = None
EXPORT_CONTENT: Path = None
EXPORT_GAME: Path = None
#IMPORT_LEAFIEST_GAME,IMPORT_LEAFIEST_CONTENT,EXPORT_LEAFIEST_GAME,EXPORT_LEAFIEST_CONTENT
gameinfo: KV = None
gameinfo2: KV = None

IMPORT_MOD = ""
DOTA2: bool = False
ADJ: bool = False
STEAMVR: bool = False
HLVR: bool = False
SBOX: bool = False
CS2: bool = False

destmod: eS2Game = None

def update_destmod(new_dest: eS2Game):
    global destmod
    destmod = new_dest
    for game in eS2Game.__members__.keys():
        globals()[game.upper()] = False
    globals()[new_dest.value.upper()] = True

update_destmod(eS2Game(args_known.branch if args_known.branch else "hlvr"))
import_context: dict = None
RemapTable: KVUtilFile = None

_mod: Callable = None
_recurse: Callable = None
_dest: Callable = None
output: Callable = None


from functools import wraps
def add_property(cls):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)
        setattr(cls, func.__name__, property(fget=wrapper))
        return func
    return decorator

def add_method(cls):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)
        setattr(cls, func.__name__, wrapper)
        return func
    return decorator


def in_source2_environment():
    return ROOT is not None

def argv_error(*args, **kwargs):
    arg_parser.print_usage()
    #print("ERROR:", *args, **kwargs)
    raise SystemExit(*args)

def parse_in_path():
    global IMPORT_CONTENT, IMPORT_GAME, EXPORT_CONTENT, EXPORT_GAME
    global gameinfo, gameinfo2, IMPORT_MOD    

    in_path = Path(args_known.src1gameinfodir)
    if not in_path.exists():
        argv_error(f"src1 game path does not exist \"{in_path}\"")
    if in_path.is_file() and in_path.name == 'gameinfo.txt':
        in_path = in_path.parent
    gi_txt = in_path / 'gameinfo.txt'
    if not gi_txt.is_file():
        argv_error(f"gameinfo.txt not found inside src1 mod `{in_path.name}`")
    try:
        gameinfo = KV.FromFile(gi_txt)
    except Exception:
        print("Warning: Error reading gameinfo.txt")
    IMPORT_GAME = in_path
    IMPORT_MOD = in_path.name
    if IMPORT_GAME.parent.name == 'game':  # Source 2 dir
        eEngineFolder.update_root(IMPORT_GAME.parents[1])
        IMPORT_CONTENT = CONTENTROOT / IMPORT_GAME.name

def parse_out_path(source2_mod: Path):
    "Must call after parse_in_path"
    global IMPORT_CONTENT, IMPORT_GAME, EXPORT_CONTENT, EXPORT_GAME
    global destmod, gameinfo, gameinfo2

    if source2_mod.is_absolute():
        if source2_mod.is_file():
            argv_error("Cannot specify file as export game")
        for possible_rel in (GAMEROOT, CONTENTROOT):#, ROOT):
            if possible_rel is not None and source2_mod.is_relative_to(possible_rel):
                source2_mod = source2_mod.relative_to(possible_rel)
        if source2_mod.is_absolute():  # Relativity loop above didnt work
            for p_index, p in enumerate(source2_mod.parts[-3:-1]):
                if p in ('content', 'game'):  # has game/content at -2 or -3
                    p_index+=len(source2_mod.parts)-3
                    # Importing from a source 2 app into different source 2 app.
                    # The latter becomes root (script's working environment).
                    eEngineFolder.update_root(Path(*source2_mod.parts[:p_index]))
                    source2_mod = Path(*source2_mod.parts[p_index+1:])
                    break
            if p not in ('content', 'game'):  # Export game has no game-content structure (sbox?)
                EXPORT_GAME = EXPORT_CONTENT = source2_mod
    elif not in_source2_environment():
        argv_error(f"Cannot figure out where \"{source2_mod}\" is located. Please correct or use absolute path.")

    if not source2_mod.is_absolute() and len(source2_mod.parts) <=3:
        EXPORT_GAME = GAMEROOT / source2_mod
        EXPORT_CONTENT = CONTENTROOT / source2_mod

    elif EXPORT_GAME is EXPORT_CONTENT is None:
        argv_error(f"Invalid export game \"{source2_mod}\"")


    # if not forcing a branch, try to guess it from the path
    if not args_known.branch:
        pp = {
            "steamtours": eS2Game.steamvr,
            "hlvr": eS2Game.hlvr,
            "sbox": eS2Game.sbox,
            "s&box": eS2Game.sbox,
            "steampal": eS2Game.adj,
            "dota": eS2Game.dota2,
            "csgo": eS2Game.cs2,
        }
        for p in EXPORT_GAME.parts:
            for k, v in pp.items():
                if k in p:
                    update_destmod(v)
                    break
    # Optionals
    
    # Done Parsing. Fill variables
    global import_context, RemapTable
    global _mod, _recurse, _dest, output
    
    # default import context
    import_context = {
        'mod': None,
        'recurse': True,
        'importfunc': 'integ',
        'src': IMPORT_GAME,
        'dest': EXPORT_CONTENT,
        'ignoresource2namefixup': False,
        'getSkinningFromLod0': False,
    }
    RemapTable = KVUtilFile.RemapTable()

    _mod = lambda: import_context['mod']
    _recurse = lambda: import_context['recurse']
    _dest = lambda: import_context['dest']

    @add_property(Path)
    def local(self):
        try: return self.relative_to(import_context['src'])
        except ValueError:
            return self.relative_to(import_context['dest'])

    @add_property(Path)
    def legacy_local(self):
        return self.relative_to(import_context['src'] / importing)

    def output(input, out_ext=None, dest=None) -> Path:
        if dest is None:
            dest = _dest()
        try: out = dest / input.local
        except Exception: out = dest / input
        #out = source2namefixup(out)
        if out_ext is not None:
            return out.with_suffix(out_ext)
        return out

def parse_unknowns(submodule_globals: dict[str, Any]):
    def try_assign():
        for arg in args_unknown:
            arg = arg.lstrip('-').upper()
            if not arg.startswith(var):
                continue
            value = arg[len(var):].lstrip('= ')
            if value.isnumeric():
                value = int(value)
            elif value.lower() in ('true', 'false'):
                value = value.lower() == 'true'
            submodule_globals[var] = value
            break


    for var in submodule_globals:
        if not var.isupper():
            continue
        try_assign()


def parse_argv(submodule_globals: None | dict[str, Any] = None):
    if not args_known.src1gameinfodir:
        argv_error(f"Missing required argument: -i | --src1gameinfodir")
    parse_in_path()
    if not args_known.game:
        argv_error(f"Missing required argument: -e | --game")
    parse_out_path(Path(args_known.game))
    if submodule_globals:
        parse_unknowns(submodule_globals)

importing = Path()
filter_=args_known.filter

if __name__ == 'shared.base_utils2':
    #print(__name__, 'parse on import?')
    pass

elif __name__ == '__main__':
    parse_argv()
    print(f"{ROOT=}\n{IMPORT_CONTENT=}\n{IMPORT_GAME=}\n{EXPORT_CONTENT=}\n{EXPORT_GAME=}")
    print(f"{gameinfo['game']=}")
    print(f"{destmod=}")
    print(f"{filter_=}")
    print(BIN, eEngineUtils.dmxconvert.value, eEngineUtils.dmxconvert.avaliable())
    print(args_known.__dict__)

    import unittest
    class Test_ParsedPaths(unittest.TestCase):
        def test_s2_export(self):
            if EXPORT_CONTENT != EXPORT_GAME:
                self.assertEqual(EXPORT_CONTENT.parts.count('content'), 1)
                self.assertEqual(EXPORT_GAME.parts.count('game'), 1)

        def test_export_exist(self):
            self.assertTrue(EXPORT_CONTENT.is_dir())
            self.assertTrue(EXPORT_GAME.is_dir())
    
    import sys;sys.argv = sys.argv[:1]
    
    unittest.main()
    raise SystemExit(0)

@add_method(Path)
def as_posix(self) -> str:
    """pathlib's as_posix replaces '/' with '/' on linux 🤦"""
    return str(self).replace('\\', '/').lower()

@add_method(Path)
def without_spaces(self, repl = '_') -> Path:
    return self.parent / self.name.replace(' ', repl)

@add_method(Path)
def lowercase(self) -> Path:
    return Path(*(str(part).lower() for part in self.parts))

@add_method(Path)
def MakeDir(self):
    "parents=True, exist_ok=True"
    self.mkdir(parents=True, exist_ok=True)

def src(local_path: Path) -> Path:
    return import_context['src'] / local_path


def collect(root, inExt, outExt, existing:bool = False, outNameRule = None, searchPath = None, match = None, skiplist = None):
    if not isinstance(outExt, (set, tuple, list)):
        outExt = ((outExt),) # support multiple output extensions

    if searchPath is None:
        searchPath = src(root)
    if skiplist is None:    skiplist = _get_blacklist(root)

    if searchPath.is_file():
        if searchPath.suffix == inExt:
            yield searchPath
        else: print(f"~ File suffix is not a {inExt}")

    elif searchPath.is_dir():
        skipCountExists, skipCountBlacklist = 0, 0
        print(f'\n- %sSearching for%s %s files...' % (
            "Shallow "*(not _recurse()),
            " unimported"*(not existing),
            f"[ {match} ]" if match else inExt,
        ))
        if match is None:
            match = ('**/'*_recurse()) + '*' + inExt

        for filePath in globsort(searchPath.glob(match)):
            skip_reason = ''
            if filter_ is not None:
                if not fnmatch.fnmatch(filePath, filter_):
                    continue
            if outNameRule:
                possibleNameList = outNameRule(filePath)
            else: possibleNameList = filePath
            if not isinstance(possibleNameList, (list, GeneratorType)): possibleNameList = [possibleNameList] # support multiple output names

            for filePath2 in possibleNameList: # try a number of possible outputs. default is list() which will give one output
                if skip_reason: break
                for outExt_ in outExt:
                    if skip_reason: break
                    if not existing and output(filePath2, outExt_, import_context['dest']).exists():
                        skipCountExists += 1
                        skip_reason = 'already-exist'

            for skip_match in skiplist:
                if skip_reason: break
                if (skip_match.replace("\\", "/") in filePath2.local.as_posix()) or filePath2.match(skip_match):
                    skipCountBlacklist += 1
                    skip_reason = 'blacklist'

            if skip_reason:
                skip(skip_reason, filePath2)
                continue #del files_with_ext[files_with_ext.index(filePath)]
            yield filePath

        if skipCountExists or skipCountBlacklist:
            print(' '*4 + f"Skipped: " + f"{skipCountExists} already imported | "*(not existing) +\
                                    f"{skipCountBlacklist} found in blacklist"
            )
    else:
        print("ERROR while searching: Does not exist:", searchPath)

def source2namefixup(path: Path):
    return path.parent / path.name.lower().replace(' ', '_')

#def overwrite_allowed(path, bAllowed=import_context['overwrite']):
#    return path.exists() and bAllowed

def skip(skip_reason: str, path: Path):
    status(f"- skipping [{skip_reason}]: {path.local.as_posix()}")

MOCK = False
def globsort(iterable_files: Iterable[Path]) -> list[Path]:
    if MOCK:
        return sorted(iterable_files)
    return iterable_files

DEBUG = False
def msg(*args, **kwargs):
    if DEBUG:
        print("@ DBG:", *args, **kwargs)

def warn(*args, **kwargs): print("WARNING:", *args, **kwargs)
def WARN(*args, **kwargs):  # TODO: source1importwarnings_lastrun.txt
    print("*** WARNING:", *args, **kwargs)

def status(text):
    print(text, end='\x1b[1K\r')

from os import stat
from zlib import crc32
def get_crc(fpath: Path):
    crc = 0
    with open(fpath, 'rb', 65536) as ins:
        for _ in range(int((stat(fpath).st_size / 65536)) + 1):
            crc = crc32(ins.read(65536), crc)
    return '%08X' % (crc & 0xFFFFFFFF)

import json
def _get_blacklist(root):
    json_path = Path(__file__).parent / "import_blacklist.json"
    try:
        with open(json_path, "r") as fp:
            return json.load(fp).get(str(root), set())
    except Exception as ex:
        print(type(ex), "COULDNT GET BLACKLIST", json_path)
        return set()

def GetJson(jsonPath: Path, bCreate: bool = False) -> dict:
    if not jsonPath.is_file():
        if bCreate:
            jsonPath.parent.MakeDir()
            open(jsonPath, 'a').close()
        return {}
    with open(jsonPath) as fp:
        try:
            return json.load(fp)
        except json.decoder.JSONDecodeError:
            return {}

def UpdateJson(jsonPath: Path, update: dict) -> dict:
    with open(jsonPath, 'w+') as fp:
        try: stored = json.load(fp)
        except json.decoder.JSONDecodeError:
            stored = {}
        stored.update(update)
    
        json.dump(update, fp, sort_keys=True, indent=4)
    return #stored