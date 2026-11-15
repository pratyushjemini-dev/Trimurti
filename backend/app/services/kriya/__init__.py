"""
Krīya (क्रिया) — Universal Provider-Independent Tool Execution & Dispatching Subsystem.
Modularized into domain-specific tool modules:
- time_tools: Timezone resolution, current time, current date
- calc_tools: Safe AST mathematical evaluation
- memory_tools: Persistent memory operations (Smṛti)
- search_tools: Web search intelligence and local RAG retrieval
- system_tools: Mac applications, Apple Music, platform state, process/port inspection
- browser_tools: Browser automation, navigation, and compiler workflows
- vision_tools: Screen capture, visual inspection, and difference detection
- workspace_tools: Sandboxed filesystem operations and development commands
- dispatcher: Central tool registry and execution engine
"""

from app.services.kriya.tool_model import KriyaTool
from app.services.kriya.dispatcher import KriyaDispatcher, kriya_dispatcher

from app.services.kriya.time_tools import (
    LOCATION_TIMEZONE_MAP,
    get_machine_timezone,
    resolve_timezone,
    get_current_time,
    get_current_date,
)
from app.services.kriya.calc_tools import calculator
from app.services.kriya.memory_tools import (
    save_memory,
    retrieve_memory,
    delete_memory,
    list_memories,
)
from app.services.kriya.search_tools import web_search, search_knowledge
from app.services.kriya.system_tools import (
    open_application,
    close_application,
    focus_application,
    get_active_application,
    open_url,
    control_apple_music,
    get_system_state,
    check_process_running,
    check_service_port,
)
from app.services.kriya.browser_tools import (
    browser_navigate,
    browser_paste_code,
    browser_run_code,
    browser_enter_input,
    browser_observe_output,
    browser_compiler_workflow,
)
from app.services.kriya.vision_tools import (
    take_screenshot,
    inspect_screen,
    observe_screen,
    understand_screen,
    detect_screen_change,
)
from app.services.kriya.workspace_tools import (
    list_directory,
    read_file,
    create_file,
    create_folder,
    move_file,
    delete_file,
    run_development_command,
)

__all__ = [
    "KriyaTool",
    "KriyaDispatcher",
    "kriya_dispatcher",
    "LOCATION_TIMEZONE_MAP",
    "get_machine_timezone",
    "resolve_timezone",
    "get_current_time",
    "get_current_date",
    "calculator",
    "save_memory",
    "retrieve_memory",
    "delete_memory",
    "list_memories",
    "web_search",
    "search_knowledge",
    "open_application",
    "close_application",
    "focus_application",
    "get_active_application",
    "open_url",
    "control_apple_music",
    "get_system_state",
    "check_process_running",
    "check_service_port",
    "browser_navigate",
    "browser_paste_code",
    "browser_run_code",
    "browser_enter_input",
    "browser_observe_output",
    "browser_compiler_workflow",
    "take_screenshot",
    "inspect_screen",
    "observe_screen",
    "understand_screen",
    "detect_screen_change",
    "list_directory",
    "read_file",
    "create_file",
    "create_folder",
    "move_file",
    "delete_file",
    "run_development_command",
]
