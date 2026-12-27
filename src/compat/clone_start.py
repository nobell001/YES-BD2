"""Leave game startup to the clone job when ok starts its Qt runtime."""


def install_clone_start_guard(runtime):
    start_runtime = runtime.start_runtime

    def start_once():
        runtime.start_runtime = start_runtime
        if runtime.args.get("task", 0) or runtime.should_init_task_manager_headless():
            return start_runtime()
        controller = runtime.app.start_controller
        start = controller.start

        def start_game(*args, **kwargs):
            from src.ui.shell import autorun

            if not args and not kwargs and autorun.defer_game_start():
                runtime.device_manager.refresh()
                return
            return start(*args, **kwargs)

        # Limit the guard to ok's synchronous startup. Manual starts and
        # later tasks must remain available regardless of the auto-run choice.
        controller.start = start_game
        try:
            return start_runtime()
        finally:
            controller.start = start

    runtime.start_runtime = start_once
