"""Stage immutable assets and revalidated HTML/version feed; no live publishing."""
import argparse
from pathlib import Path
from web.assets import stage_public


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('build/web-public'))
    args=parser.parse_args()
    print(stage_public(args.output))


if __name__=='__main__':main()
