"""RxSort touchscreen entry point."""
import argparse

def main():
    p = argparse.ArgumentParser()
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--supervised-demo", action="store_true",
                   help="Enable supervised prototype demonstration motion")
    modes.add_argument("--unsupervised-demo", action="store_true",
                       help="Single-scan-button demonstration without per-cycle operator checks")
    args = p.parse_args()
    if args.supervised_demo or args.unsupervised_demo:
        print("DEMONSTRATION ONLY. No medication intended for consumption.")
        if args.unsupervised_demo:
            print("Unsupervised UI demo: one dedicated specimen per scan, stay beside the power disconnect.")
            print("No position or delivery sensor: commanded bins are NOT verified physical destinations.")
        print("Empty bins, align bin 1, retract pusher with motor power isolated, and verify guards and power disconnect.")
        if input("Type READY only after physically checking all conditions: ").strip() != "READY":
            return
    import customtkinter as ctk
    from ui.rxsort_ui import RxSortUI, UI_SCALE
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
    ctk.set_widget_scaling(UI_SCALE)
    ctk.set_window_scaling(1.0)
    RxSortUI(supervised_demo=args.supervised_demo, unsupervised_demo=args.unsupervised_demo).mainloop()

if __name__ == "__main__":
    main()
