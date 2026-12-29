from reed.app import main

# The guard matters: the render worker is started with multiprocessing "spawn",
# which re-imports this module in the child process.
if __name__ == "__main__":
    raise SystemExit(main())
