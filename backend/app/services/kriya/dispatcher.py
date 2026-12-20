"""
Krīya Dispatcher — Universal Provider-Independent Tool Dispatcher for NARAD.
Manages tool registration, OpenAI / Gemini schema generation, argument normalization,
security policy enforcement via ActionPolicy, and safe async/sync execution.
"""

import asyncio
import inspect
import logging
from typing import Dict, Any, List, Optional, Callable

from app.services.action_policy import action_policy
from app.services.kriya.tool_model import KriyaTool

from app.services.kriya.time_tools import get_current_time, get_current_date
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

import concurrent.futures as _cf
# Dedicated pool so sync tools never starve on the default executor
# (shared with connectivity probes, TTS, etc. under load).
_TOOL_EXECUTOR = _cf.ThreadPoolExecutor(max_workers=8, thread_name_prefix="kriya-tool")

logger = logging.getLogger(__name__)


class KriyaDispatcher:
    """
    Krīya (क्रिया) — Universal Provider-Independent Tool Dispatcher for NARAD.
    Manages schemas, dispatches tool execution, handles synchronous & asynchronous
    handlers, and isolates errors.
    """

    def __init__(self):
        self._tools: Dict[str, KriyaTool] = {}
        self._register_default_tools()

    def _register_default_tools(self):
        """Register the core initial toolset for Krīya V1."""
        # 1. get_current_time
        self.register_tool(KriyaTool(
            name="get_current_time",
            description="Get the current time, date, day of the week, and timezone information for a given city, country, or region.",
            parameters={
                "type": "object",
                "properties": {
                    "location": {
                        "type": ["string", "null"],
                        "description": "The city, country, or region (e.g., 'New York', 'India', 'Tokyo', 'London', 'San Francisco'). Defaults to the host machine's local timezone if null or omitted."
                    }
                }
            },
            handler=get_current_time
        ))

        # 2. get_current_date
        self.register_tool(KriyaTool(
            name="get_current_date",
            description="Get the current calendar date, day of the week, and year for a given location or machine local timezone.",
            parameters={
                "type": "object",
                "properties": {
                    "location": {
                        "type": ["string", "null"],
                        "description": "Optional city, region, or timezone. Defaults to host machine's local timezone if null or omitted."
                    }
                }
            },
            handler=get_current_date
        ))

        # 3. calculator
        self.register_tool(KriyaTool(
            name="calculator",
            description="Evaluate a mathematical expression safely (e.g. '847 * 392', 'sqrt(144) + 10', '2 ** 10'). Use this whenever the user asks to calculate or perform math.",
            parameters={
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "The mathematical expression to evaluate (e.g. '847 * 392')."
                    }
                },
                "required": ["expression"]
            },
            handler=calculator
        ))

        # 4. save_memory (Smṛti)
        self.register_tool(KriyaTool(
            name="save_memory",
            description="Save or update a persistent fact, preference, or detail about the user in Smṛti persistent memory. Use ONLY when the user explicitly asks to remember, save, or store information.",
            parameters={
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "The concise identifier or key for the memory (e.g., 'name', 'location', 'favorite_food')."
                    },
                    "value": {
                        "type": "string",
                        "description": "The fact or detail to remember (e.g., 'Pratyush')."
                    },
                    "category": {
                        "type": ["string", "null"],
                        "description": "Optional category (e.g., 'personal', 'preference', 'work', 'general'). Pass null or omit for 'general'."
                    }
                },
                "required": ["key", "value"]
            },
            handler=save_memory
        ))

        # 5. retrieve_memory (Smṛti)
        self.register_tool(KriyaTool(
            name="retrieve_memory",
            description="Retrieve a specific persistent memory from Smṛti by its key.",
            parameters={
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "The identifier or key of the memory to look up (e.g., 'name', 'user_name')."
                    }
                },
                "required": ["key"]
            },
            handler=retrieve_memory
        ))

        # 6. delete_memory (Smṛti)
        self.register_tool(KriyaTool(
            name="delete_memory",
            description="Forget or delete a persistent memory from Smṛti. Use when the user asks to forget, delete, or remove stored information (e.g. 'Forget my name').",
            parameters={
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "The identifier or key of the memory to forget/delete (e.g., 'name', 'user_name')."
                    }
                },
                "required": ["key"]
            },
            handler=delete_memory
        ))

        # 7. list_memories (Smṛti)
        self.register_tool(KriyaTool(
            name="list_memories",
            description="List all saved persistent memories from Smṛti. Use ONLY when the user explicitly requests to see all stored memories or what NARAD remembers.",
            parameters={
                "type": "object",
                "properties": {
                    "category": {
                        "type": ["string", "null"],
                        "description": "Optional category filter. Pass null or omit to list all memories."
                    }
                }
            },
            handler=list_memories
        ))

        # 8. web_search (Web Intelligence V2.1)
        self.register_tool(KriyaTool(
            name="web_search",
            description=(
                "Search the live web for current events, breaking news, official documentation, "
                "or real-time external facts. Use this whenever the user asks about current happenings, "
                "external documentation, or information that requires up-to-date online search. "
                "DO NOT use this for personal questions about the user (use Smṛti instead) or mathematical expressions (use calculator)."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query to look up on the web (e.g., 'official Groq GPT-OSS-120B documentation', 'latest major AI news')."
                    },
                    "max_results": {
                        "type": ["integer", "null"],
                        "description": "Optional maximum number of search results to return (default 5, max 10)."
                    }
                },
                "required": ["query"]
            },
            handler=web_search,
            timeout=20
        ))

        # 9. search_knowledge (Local Knowledge Base V2.2)
        self.register_tool(KriyaTool(
            name="search_knowledge",
            description=(
                "Search indexed local documents in the Knowledge Base for facts, project details, "
                "architecture descriptions, or answers contained within local files (PDF, TXT, MD, DOCX). "
                "Use this whenever the user asks 'according to the document...', 'what does my document say about...', "
                "or asks questions regarding uploaded knowledge base files. "
                "DO NOT use this for personal facts about the user (use Smṛti) or current online news (use web_search)."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query or keywords to locate within indexed local documents."
                    },
                    "max_results": {
                        "type": ["integer", "null"],
                        "description": "Optional maximum number of relevant document passages to retrieve (default 4)."
                    }
                },
                "required": ["query"]
            },
            handler=search_knowledge
        ))

        # =====================================================================
        # NARAD V4 Computer & System Control Tools
        # =====================================================================

        # 10. open_application
        self.register_tool(KriyaTool(
            name="open_application",
            description="Open or launch an application on the Mac (e.g., 'Music', 'Safari', 'Chrome', 'Calculator', 'VS Code', 'Terminal'), optionally with a target path.",
            parameters={
                "type": "object",
                "properties": {
                    "application": {
                        "type": "string",
                        "description": "The name or friendly alias of the application to launch (e.g., 'Music', 'Calculator', 'Safari', 'VS Code')."
                    },
                    "path": {
                        "type": ["string", "null"],
                        "description": "Optional directory or file path to open in the target application."
                    }
                },
                "required": ["application"]
            },
            handler=open_application,
            permission_level=0,
            timeout=10,
        ))

        # 11. close_application
        self.register_tool(KriyaTool(
            name="close_application",
            description="Gracefully quit or close a running application on the Mac.",
            parameters={
                "type": "object",
                "properties": {
                    "application": {
                        "type": "string",
                        "description": "The application name to close."
                    }
                },
                "required": ["application"]
            },
            handler=close_application,
            permission_level=3,
            timeout=10,
        ))

        # 12. focus_application
        self.register_tool(KriyaTool(
            name="focus_application",
            description="Bring an application to the foreground and activate its window.",
            parameters={
                "type": "object",
                "properties": {
                    "application": {
                        "type": "string",
                        "description": "The application name to bring forward."
                    }
                },
                "required": ["application"]
            },
            handler=focus_application,
            permission_level=1,
            timeout=8,
        ))

        # 13. get_active_application
        self.register_tool(KriyaTool(
            name="get_active_application",
            description="Query the frontmost application currently in focus on macOS.",
            parameters={
                "type": "object",
                "properties": {}
            },
            handler=get_active_application,
            permission_level=0,
            timeout=6,
        ))

        # 14. open_url
        self.register_tool(KriyaTool(
            name="open_url",
            description="Open a public HTTP or HTTPS web URL in the default browser.",
            parameters={
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "The complete http or https URL to navigate to."
                    }
                },
                "required": ["url"]
            },
            handler=open_url,
            permission_level=0,
            timeout=8,
        ))

        # 14b. browser_navigate
        self.register_tool(KriyaTool(
            name="browser_navigate",
            description="Open or navigate to an authorized public URL specifically in a browser (e.g. Firefox, Safari, Chrome).",
            parameters={
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "The complete http or https URL to navigate to."
                    },
                    "browser": {
                        "type": "string",
                        "description": "Target browser application (e.g. 'Firefox', 'Safari', 'Chrome'). Default is 'Firefox'."
                    }
                },
                "required": ["url"]
            },
            handler=browser_navigate,
            permission_level=0,
            timeout=10,
        ))

        # 14c. browser_paste_code
        self.register_tool(KriyaTool(
            name="browser_paste_code",
            description="Paste source code into the active web compiler or editor, optionally selecting all existing text first.",
            parameters={
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Source code text to paste."
                    },
                    "browser": {
                        "type": "string",
                        "description": "Target browser application. Default is 'Firefox'."
                    },
                    "select_all": {
                        "type": "boolean",
                        "description": "Whether to select all existing code before pasting (default true)."
                    }
                },
                "required": ["code"]
            },
            handler=browser_paste_code,
            permission_level=1,
            timeout=10,
        ))

        # 14d. browser_run_code
        self.register_tool(KriyaTool(
            name="browser_run_code",
            description="Trigger code execution or Run command in the active browser compiler.",
            parameters={
                "type": "object",
                "properties": {
                    "browser": {
                        "type": "string",
                        "description": "Target browser application. Default is 'Firefox'."
                    }
                }
            },
            handler=browser_run_code,
            permission_level=1,
            timeout=8,
        ))

        # 14e. browser_enter_input
        self.register_tool(KriyaTool(
            name="browser_enter_input",
            description="Enter standard input text (stdin) into the terminal/input area of the active compiler and press Return.",
            parameters={
                "type": "object",
                "properties": {
                    "input_text": {
                        "type": "string",
                        "description": "Input text to provide to standard input (e.g. '153')."
                    },
                    "browser": {
                        "type": "string",
                        "description": "Target browser application. Default is 'Firefox'."
                    }
                },
                "required": ["input_text"]
            },
            handler=browser_enter_input,
            permission_level=1,
            timeout=8,
        ))

        # 14f. browser_observe_output
        self.register_tool(KriyaTool(
            name="browser_observe_output",
            description="Capture screen and observe browser execution output and verification evidence via Trinetra.",
            parameters={
                "type": "object",
                "properties": {
                    "expected_keywords": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional expected output keywords to verify (e.g. ['Armstrong number', '153'])."
                    }
                }
            },
            handler=browser_observe_output,
            permission_level=0,
            timeout=12,
        ))

        # 14g. browser_compiler_workflow
        self.register_tool(KriyaTool(
            name="browser_compiler_workflow",
            description="Execute complete verified online compiler workflow (open compiler, paste code, run, enter stdin, and verify output).",
            parameters={
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Complete source code to compile and run."
                    },
                    "input_val": {
                        "type": "string",
                        "description": "Standard input value to pass to the program (e.g. '153')."
                    },
                    "compiler_url": {
                        "type": "string",
                        "description": "URL of the online compiler. Default is Programiz C compiler."
                    },
                    "browser": {
                        "type": "string",
                        "description": "Target browser. Default is 'Firefox'."
                    }
                },
                "required": ["code"]
            },
            handler=browser_compiler_workflow,
            permission_level=1,
            timeout=25,
        ))

        # 15. take_screenshot
        self.register_tool(KriyaTool(
            name="take_screenshot",
            description="Capture a screenshot of the current screen display quietly using native screencapture.",
            parameters={
                "type": "object",
                "properties": {
                    "filename": {
                        "type": ["string", "null"],
                        "description": "Optional custom filename (e.g., 'screen1.png'). Default generated with timestamp."
                    }
                }
            },
            handler=take_screenshot,
            permission_level=0,
            timeout=10,
        ))

        # 16. inspect_screen
        self.register_tool(KriyaTool(
            name="inspect_screen",
            description="Capture the screen and inspect active frontmost application for Trinetra visual reasoning.",
            parameters={
                "type": "object",
                "properties": {}
            },
            handler=inspect_screen,
            permission_level=0,
            timeout=12,
        ))

        # 16b. observe_screen
        self.register_tool(KriyaTool(
            name="observe_screen",
            description="Capture current screen, optimize image, and retrieve frontmost application state for Trinetra.",
            parameters={
                "type": "object",
                "properties": {}
            },
            handler=observe_screen,
            permission_level=0,
            timeout=12,
        ))

        # 16c. understand_screen
        self.register_tool(KriyaTool(
            name="understand_screen",
            description="Analyze screen contents, visible application, error messages, and UI controls using Trinetra.",
            parameters={
                "type": "object",
                "properties": {
                    "image_ref": {
                        "type": ["string", "null"],
                        "description": "Optional screenshot reference ID to analyze. Defaults to latest screen capture."
                    },
                    "question": {
                        "type": ["string", "null"],
                        "description": "Specific question about the screen (e.g. 'Is there an error?', 'What app is open?')."
                    }
                }
            },
            handler=understand_screen,
            permission_level=0,
            timeout=25,
        ))

        # 16d. detect_screen_change
        self.register_tool(KriyaTool(
            name="detect_screen_change",
            description="Compare before and after screenshots to determine whether a visual screen state change occurred.",
            parameters={
                "type": "object",
                "properties": {
                    "image_ref_before": {
                        "type": "string",
                        "description": "Screenshot reference ID taken before the action."
                    },
                    "image_ref_after": {
                        "type": "string",
                        "description": "Screenshot reference ID taken after the action."
                    }
                },
                "required": ["image_ref_before", "image_ref_after"]
            },
            handler=detect_screen_change,
            permission_level=0,
            timeout=10,
        ))

        # 17. control_apple_music
        self.register_tool(KriyaTool(
            name="control_apple_music",
            description=(
                "Control Apple Music playback and query state. Supported actions: 'play', 'pause', "
                "'play_track' (with track name), 'next', 'previous', 'get_status'."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "Action: 'play', 'pause', 'play_track', 'next', 'previous', 'get_status'."
                    },
                    "track": {
                        "type": ["string", "null"],
                        "description": "Track or song title when action is 'play_track'."
                    }
                },
                "required": ["action"]
            },
            handler=control_apple_music,
            permission_level=0,
            timeout=12,
        ))

        # 18. get_system_state
        self.register_tool(KriyaTool(
            name="get_system_state",
            description="Retrieve platform, architecture, frontmost application, and system state.",
            parameters={
                "type": "object",
                "properties": {}
            },
            handler=get_system_state,
            permission_level=0,
            timeout=6,
        ))

        # =====================================================================
        # NARAD V4 Sandboxed Filesystem & Development Tools
        # =====================================================================

        # 19. list_directory
        self.register_tool(KriyaTool(
            name="list_directory",
            description="List directory entries within the authorized workspace or sandbox directory.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": ["string", "null"],
                        "description": "Directory path to list. Defaults to the sandbox directory if omitted."
                    }
                }
            },
            handler=list_directory,
            permission_level=0,
            timeout=8,
        ))

        # 20. read_file
        self.register_tool(KriyaTool(
            name="read_file",
            description="Read text file content safely from within the authorized workspace or sandbox.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path to the file to read."
                    },
                    "max_bytes": {
                        "type": ["integer", "null"],
                        "description": "Maximum bytes to read (default 16384)."
                    }
                },
                "required": ["path"]
            },
            handler=read_file,
            permission_level=0,
            timeout=8,
        ))

        # 21. create_file
        self.register_tool(KriyaTool(
            name="create_file",
            description="Create or write content to a file within the authorized workspace or sandbox.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Destination file path inside the workspace or sandbox."
                    },
                    "content": {
                        "type": "string",
                        "description": "Text content to write."
                    }
                },
                "required": ["path", "content"]
            },
            handler=create_file,
            permission_level=2,
            timeout=10,
        ))

        # 22. create_folder
        self.register_tool(KriyaTool(
            name="create_folder",
            description="Create a directory within the authorized workspace or sandbox.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Directory path to create inside the workspace or sandbox."
                    }
                },
                "required": ["path"]
            },
            handler=create_folder,
            permission_level=2,
            timeout=8,
        ))

        # 23. move_file
        self.register_tool(KriyaTool(
            name="move_file",
            description="Move or rename a file within the authorized workspace or sandbox.",
            parameters={
                "type": "object",
                "properties": {
                    "source": {
                        "type": "string",
                        "description": "Source file path."
                    },
                    "destination": {
                        "type": "string",
                        "description": "Destination file path."
                    }
                },
                "required": ["source", "destination"]
            },
            handler=move_file,
            permission_level=2,
            timeout=10,
        ))

        # 24. delete_file
        self.register_tool(KriyaTool(
            name="delete_file",
            description="Delete a file from the authorized workspace or sandbox. Requires user confirmation.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "File path to delete."
                    }
                },
                "required": ["path"]
            },
            handler=delete_file,
            permission_level=3,
            timeout=10,
        ))

        # 25. run_development_command
        self.register_tool(KriyaTool(
            name="run_development_command",
            description="Run an authorized development command from the allowlist (e.g. 'git status', 'npm run build', 'pytest'). Requires user confirmation.",
            parameters={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The command string to execute (must start with an allowed prefix: git status, git diff, pytest, npm run build, etc.)."
                    }
                },
                "required": ["command"]
            },
            handler=run_development_command,
            permission_level=2,
            timeout=30,
        ))

        # =====================================================================
        # NARAD V6 Autonomous Engine & Diagnostic Tools
        # =====================================================================

        # 26. check_process_running
        self.register_tool(KriyaTool(
            name="check_process_running",
            description="Check if a specific process is currently running on the system (e.g. 'node', 'uvicorn', 'vite', 'python').",
            parameters={
                "type": "object",
                "properties": {
                    "process_name": {
                        "type": "string",
                        "description": "Name or pattern of the process to inspect."
                    }
                },
                "required": ["process_name"]
            },
            handler=check_process_running,
            permission_level=0,
            timeout=5,
        ))

        # 27. check_service_port
        self.register_tool(KriyaTool(
            name="check_service_port",
            description="Check whether a local TCP service port is active and listening (e.g. 8000 for backend, 5173 for Vite, 3000).",
            parameters={
                "type": "object",
                "properties": {
                    "port": {
                        "type": "integer",
                        "description": "Port number to check (e.g. 8000, 5173, 3000)."
                    },
                    "host": {
                        "type": ["string", "null"],
                        "description": "Host to check (default '127.0.0.1')."
                    }
                },
                "required": ["port"]
            },
            handler=check_service_port,
            permission_level=0,
            timeout=5,
        ))

    def register_tool(self, tool: KriyaTool):
        """Register a new tool in the Krīya registry."""
        self._tools[tool.name] = tool
        logger.info(f"[Krīya] Registered tool: '{tool.name}' (Level {tool.permission_level})")

    def get_tool(self, name: str) -> Optional[KriyaTool]:
        """Retrieve tool by name."""
        return self._tools.get(name)

    def get_schemas(self, format: str = "openai") -> List[Dict[str, Any]]:
        """
        Get all tool schemas in requested provider format.
        format: 'openai' (for Groq, OpenAI, Mistral) or 'gemini' (for Google Gemini)
        """
        if format.lower() == "gemini":
            return [tool.to_gemini_schema() for tool in self._tools.values()]
        return [tool.to_openai_schema() for tool in self._tools.values()]

    def list_tools(self) -> List[str]:
        """Return the list of all registered tool names."""
        return list(self._tools.keys())

    def _normalize_arguments(self, handler: Callable, arguments: Any) -> Dict[str, Any]:
        """
        Normalize arguments safely before dispatching to handler:
        - Ensures arguments is a dictionary.
        - Converts null/none string tokens or None values to handler defaults or None.
        - Filters out unknown/hallucinated arguments unless the handler accepts **kwargs.
        """
        clean_args = arguments if isinstance(arguments, dict) else {}
        try:
            sig = inspect.signature(handler)
        except Exception:
            return clean_args

        has_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        normalized: Dict[str, Any] = {}

        for param_name, param in sig.parameters.items():
            if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                continue

            if param_name in clean_args:
                val = clean_args[param_name]
                # Normalize null, None, or null-like string tokens
                if val is None or (isinstance(val, str) and val.strip().lower() in ("null", "none", "undefined")):
                    if param.default is not inspect.Parameter.empty:
                        normalized[param_name] = param.default
                    else:
                        normalized[param_name] = None
                else:
                    normalized[param_name] = val
            elif param.default is inspect.Parameter.empty:
                # Let default parameter value apply if omitted
                pass

        if has_kwargs:
            for k, v in clean_args.items():
                if k not in normalized and k not in sig.parameters:
                    normalized[k] = v

        return normalized

    async def execute_tool(
        self,
        name: str,
        arguments: Dict[str, Any],
        confirmation_id: Optional[str] = None,
        task_id: Optional[str] = None,
    ) -> Any:
        """
        Execute a registered tool safely with provided arguments.
        Enforces ActionPolicy (Levels 0-4) before execution.
        Returns the tool result dictionary or structured error payload.
        """
        tool = self._tools.get(name)
        if not tool:
            logger.warning(f"[Krīya] Unrecognized tool invoked: '{name}'")
            return {"error": f"Tool '{name}' is not recognized or supported by Krīya.", "status": "error"}

        try:
            logger.info(f"[Krīya Dispatcher] Executing tool '{name}' with raw arguments: {arguments}")
            normalized_args = self._normalize_arguments(tool.handler, arguments)
            logger.info(f"[Krīya Dispatcher] Normalized arguments for '{name}': {normalized_args}")

            # Enforce Action Policy (Permission validation)
            policy_check = action_policy.evaluate_request(
                name,
                normalized_args,
                confirmation_id=confirmation_id,
                task_id=task_id,
            )
            if policy_check.blocked:
                logger.warning(f"[Krīya Security] Action '{name}' blocked: {policy_check.reason}")
                return {
                    "success": False,
                    "status": "blocked",
                    "level": policy_check.level,
                    "error": f"Action blocked by security policy: {policy_check.reason}",
                    "action": name,
                }

            if policy_check.requires_confirmation:
                logger.info(f"[Krīya Security] Action '{name}' requires confirmation: {policy_check.confirmation_id}")
                return {
                    "success": False,
                    "status": "requires_confirmation",
                    "level": policy_check.level,
                    "confirmation_id": policy_check.confirmation_id,
                    "action_summary": policy_check.action_summary,
                    "reason": policy_check.reason,
                    "action": name,
                    "arguments": normalized_args,
                }

            timeout_sec = getattr(tool, "timeout", 15)
            if asyncio.iscoroutinefunction(tool.handler):
                result = await asyncio.wait_for(tool.handler(**normalized_args), timeout=timeout_sec)
            else:
                loop = asyncio.get_running_loop()
                result = await asyncio.wait_for(
                    loop.run_in_executor(_TOOL_EXECUTOR, lambda: tool.handler(**normalized_args)),
                    timeout=timeout_sec)
            logger.info(f"[Krīya Dispatcher] Tool '{name}' returned: {result}")
            return result
        except asyncio.TimeoutError:
            logger.error(f"[Krīya Dispatcher] Tool '{name}' timed out after {getattr(tool, 'timeout', 15)}s")
            return {"error": f"Tool '{name}' timed out.", "status": "timeout"}
        except Exception as e:
            logger.error(f"[Krīya Dispatcher] Execution of tool '{name}' failed: {e}", exc_info=True)
            return {"error": f"Tool '{name}' execution failed: {str(e)}", "status": "error"}

    def dispatch(
        self,
        name: str,
        arguments: Optional[Dict[str, Any]] = None,
        confirmation_id: Optional[str] = None,
        task_id: Optional[str] = None,
        **kwargs,
    ) -> Any:
        """Synchronous dispatch helper that runs execute_tool in event loop or thread executor."""
        args = arguments if arguments is not None else kwargs
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    return pool.submit(lambda: asyncio.run(self.execute_tool(name, args, confirmation_id=confirmation_id, task_id=task_id))).result()
            else:
                return loop.run_until_complete(self.execute_tool(name, args, confirmation_id=confirmation_id, task_id=task_id))
        except Exception:
            return asyncio.run(self.execute_tool(name, args, confirmation_id=confirmation_id, task_id=task_id))


# Global singleton Krīya tool dispatcher
kriya_dispatcher = KriyaDispatcher()
