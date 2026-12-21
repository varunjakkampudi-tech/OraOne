import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { Menu, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { PRODUCT_LINKS, SOLUTION_LINKS, TOP_LINKS } from "@/content/site/navigation";
import { PRIMARY_CTA, SECONDARY_CTA, SIGN_IN_CTA } from "./layout";
import { Brand } from "./Brand";

// Mobile navigation dialog. Split into its own chunk and loaded on first tap
// (see SiteLayout) so the Radix dialog code is not in every public page's
// initial bundle; dialog primitives still own focus/Escape/scroll-lock.
export function MobileMenu({ initialOpen = false }: { initialOpen?: boolean }) {
  const [open, setOpen] = useState(initialOpen);
  const groups = [
    { title: "Products", items: PRODUCT_LINKS },
    { title: "Solutions", items: SOLUTION_LINKS },
    { title: "Explore", items: TOP_LINKS },
  ];
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" size="icon" className="size-11 lg:hidden" aria-label="Open menu">
          <Menu className="size-6" aria-hidden="true" />
        </Button>
      </DialogTrigger>
      <DialogContent
        hideClose
        className="top-0 left-0 bg-background text-foreground h-dvh max-h-dvh w-full max-w-full translate-x-0 translate-y-0 overflow-y-auto rounded-none p-6"
      >
        <div className="flex items-center justify-between">
          <DialogTitle asChild>
            <span>
              <Brand />
            </span>
          </DialogTitle>
          <DialogClose asChild>
            <Button variant="ghost" size="icon" className="size-11" aria-label="Close menu">
              <X className="size-6" aria-hidden="true" />
            </Button>
          </DialogClose>
        </div>
        <DialogDescription className="sr-only">Site navigation</DialogDescription>
        <nav aria-label="Mobile site navigation" className="mt-8 grid gap-8">
          {groups.map((group) => (
            <div key={group.title}>
              <p className="text-sm font-semibold text-muted-foreground">{group.title}</p>
              <ul className="mt-3 grid gap-1">
                {group.items.map((item) => (
                  <li key={item.to + item.label}>
                    <Link
                      to={item.to}
                      onClick={() => setOpen(false)}
                      className="block rounded-lg px-3 py-3 text-lg font-medium hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      {item.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
        <div className="mt-10 grid gap-3">
          <Button asChild size="lg" className="h-12 text-base">
            <Link to={PRIMARY_CTA.to} onClick={() => setOpen(false)}>
              {PRIMARY_CTA.label}
            </Link>
          </Button>
          <Button asChild variant="outline" size="lg" className="h-12 text-base">
            <Link to={SECONDARY_CTA.to} onClick={() => setOpen(false)}>
              {SECONDARY_CTA.label}
            </Link>
          </Button>
          <Button asChild variant="ghost" size="lg" className="h-12 text-base">
            <Link to={SIGN_IN_CTA.to} onClick={() => setOpen(false)}>
              {SIGN_IN_CTA.label}
            </Link>
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
