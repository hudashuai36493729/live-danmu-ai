"""打包入口：python -m app 与安装版程序共用同一套启动逻辑。"""

from app.desktop import main

if __name__ == "__main__":
    raise SystemExit(main())
