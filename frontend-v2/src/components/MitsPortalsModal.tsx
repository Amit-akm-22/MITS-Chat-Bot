"use client";

import React, { useState, useEffect } from "react";
import { createPortal } from "react-dom";
import {
  ExternalLink, X, Search, Globe, BookOpen, GraduationCap,
  Briefcase, Library, Award, Sparkles, Building2, ShieldCheck
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";

export interface PortalItem {
  id: string;
  name: string;
  desc: string;
  url: string;
  category: string;
  badge: string;
  highlight?: string;
  icon: React.ReactNode;
}

export const OFFICIAL_MITS_PORTALS: PortalItem[] = [
  {
    id: "nbn",
    name: "MITS NbN Portal (No-Dues, NOC, Bonafide)",
    desc: "Official portal for online student clearance, No-Dues certificate, NOC for internships/training, and bonafide letters.",
    url: "https://nbn.mitsgwalior.in/",
    category: "Student Services",
    badge: "Student Clearance",
    highlight: "No-Dues & NOC",
    icon: <ShieldCheck className="w-5 h-5 text-emerald-400" />,
  },
  {
    id: "ims",
    name: "IMS Student ERP Portal",
    desc: "Attendance monitoring, semester course registration, fee receipts, and student profile verification.",
    url: "https://ims.mitsgwalior.in/",
    category: "ERP & Academics",
    badge: "Official ERP",
    highlight: "Attendance & Fees",
    icon: <GraduationCap className="w-5 h-5 text-violet-400" />,
  },
  {
    id: "moodle",
    name: "MOODLE LMS (E-Learning)",
    desc: "Access course materials, faculty lecture slides, weekly assignments, and online quizzes.",
    url: "https://moodle.mitsgwalior.in/",
    category: "Learning",
    badge: "Active LMS",
    highlight: "Notes & Submissions",
    icon: <BookOpen className="w-5 h-5 text-indigo-400" />,
  },
  {
    id: "exam",
    name: "Examination Cell & Results",
    desc: "End-semester examination timetables, branch-wise schemes, hall tickets, and declared semester results.",
    url: "https://web.mitsgwalior.in/examination",
    category: "Exams",
    badge: "Exam Cell",
    highlight: "Results & Schemes",
    icon: <Award className="w-5 h-5 text-amber-400" />,
  },
  {
    id: "tpo",
    name: "Training & Placement Cell (T&P)",
    desc: "Campus recruitment schedules, company visit notices, CTC statistics, and summer internship drives.",
    url: "https://web.mitsgwalior.in/training-and-placement",
    category: "Careers",
    badge: "Placements",
    highlight: "Jobs & Internships",
    icon: <Briefcase className="w-5 h-5 text-emerald-400" />,
  },
  {
    id: "library",
    name: "Central Library & Digital OPAC",
    desc: "OPAC book catalog search, DELNET access, IEEE Xplore, ScienceDirect journals, and research papers.",
    url: "https://web.mitsgwalior.in/facilities/central-library",
    category: "Resources",
    badge: "E-Library",
    highlight: "Books & Journals",
    icon: <Library className="w-5 h-5 text-cyan-400" />,
  },
  {
    id: "web",
    name: "MITS Official Website",
    desc: "Latest institutional notifications, circulars, department announcements, and campus event schedules.",
    url: "https://web.mitsgwalior.in/",
    category: "Institute",
    badge: "Official Web",
    highlight: "Notices & Circulars",
    icon: <Globe className="w-5 h-5 text-blue-400" />,
  },
];

interface MitsPortalsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function MitsPortalsModal({ isOpen, onClose }: MitsPortalsModalProps) {
  const [query, setQuery] = useState("");
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  // Handle escape key
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!mounted) return null;

  const filtered = OFFICIAL_MITS_PORTALS.filter(
    (p) =>
      p.name.toLowerCase().includes(query.toLowerCase()) ||
      p.desc.toLowerCase().includes(query.toLowerCase()) ||
      p.badge.toLowerCase().includes(query.toLowerCase()) ||
      (p.highlight && p.highlight.toLowerCase().includes(query.toLowerCase()))
  );

  const modalContent = (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          key="portals-backdrop"
          className="fixed inset-0 z-[9999] flex items-center justify-center p-2.5 sm:p-6 bg-black/75 backdrop-blur-md"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          onClick={onClose}
        >
          <motion.div
        className="relative w-full max-w-3xl bg-[#0c0d16] border border-white/10 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[92dvh]"
        initial={{ opacity: 0, scale: 0.95, y: 16 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.95, y: 16 }}
        transition={{ duration: 0.2 }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Glow accent */}
        <div className="absolute top-0 left-1/4 right-1/4 h-[1px] bg-gradient-to-r from-transparent via-violet-500 to-transparent opacity-80" />

        {/* Modal Header */}
        <div className="flex items-center justify-between px-4 py-3.5 sm:px-6 sm:py-5 border-b border-white/10 bg-white/[0.02] gap-2">
          <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
            <div className="w-9 h-9 sm:w-10 sm:h-10 rounded-xl bg-violet-600/20 border border-violet-500/30 flex items-center justify-center shadow-inner shrink-0">
              <Building2 className="w-4 h-4 sm:w-5 sm:h-5 text-violet-400" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-base sm:text-lg font-bold text-white tracking-tight">Official MITS Platforms</h2>
                <span className="text-[10px] font-semibold tracking-wider uppercase px-2 py-0.5 rounded-full bg-violet-500/20 text-violet-300 border border-violet-500/30">
                  Student Portals
                </span>
              </div>
              <p className="text-[11px] sm:text-xs text-white/50 truncate">
                Direct access to Madhav Institute of Technology & Science online student services
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-lg flex items-center justify-center text-white/50 hover:text-white hover:bg-white/10 transition-colors shrink-0"
            title="Close"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Search Bar */}
        <div className="px-4 py-2.5 sm:px-6 sm:py-3 border-b border-white/5 bg-white/[0.01]">
          <div className="relative">
            <Search className="w-4 h-4 text-white/40 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search platform (IMS, Moodle, Results, Library)..."
              className="w-full pl-9 pr-4 py-2 bg-white/[0.04] border border-white/10 rounded-xl text-sm text-white placeholder-white/40 focus:outline-none focus:border-violet-500/60 focus:bg-white/[0.06] transition-all"
            />
          </div>
        </div>

        {/* Portals Grid */}
        <div className="p-4 sm:p-6 overflow-y-auto space-y-3 flex-1 custom-scrollbar">
          {filtered.length === 0 ? (
            <div className="text-center py-12 text-white/40 text-sm">
              No official portals matched &ldquo;{query}&rdquo;
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
              {filtered.map((portal) => (
                <a
                  key={portal.id}
                  href={portal.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="group relative flex flex-col justify-between p-4 rounded-xl bg-white/[0.03] hover:bg-violet-600/[0.08] border border-white/10 hover:border-violet-500/40 transition-all duration-200 hover:shadow-lg hover:shadow-violet-950/30"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2 mb-2">
                      <div className="flex items-center gap-2.5">
                        <div className="w-9 h-9 rounded-lg bg-white/[0.05] border border-white/10 flex items-center justify-center group-hover:scale-105 transition-transform">
                          {portal.icon}
                        </div>
                        <div>
                          <h3 className="text-sm font-semibold text-white group-hover:text-violet-300 transition-colors flex items-center gap-1.5">
                            {portal.name}
                          </h3>
                          <span className="text-[10px] text-white/40 font-medium">
                            {portal.highlight}
                          </span>
                        </div>
                      </div>
                      <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-white/[0.06] text-white/70 border border-white/10 group-hover:border-violet-500/30 group-hover:text-violet-200 transition-colors">
                        {portal.badge}
                      </span>
                    </div>
                    <p className="text-xs text-white/60 line-clamp-2 leading-relaxed">
                      {portal.desc}
                    </p>
                  </div>

                  <div className="mt-3.5 pt-2.5 border-t border-white/5 flex items-center justify-between text-xs font-medium text-violet-400 group-hover:text-violet-300">
                    <span className="font-mono text-[11px] text-white/40 group-hover:text-white/60 truncate max-w-[200px]">
                      {portal.url.replace(/^https?:\/\//, "")}
                    </span>
                    <span className="flex items-center gap-1 shrink-0">
                      Open <ExternalLink className="w-3.5 h-3.5 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform" />
                    </span>
                  </div>
                </a>
              ))}
            </div>
          )}
        </div>

        {/* Modal Footer */}
        <div className="px-4 py-3 sm:px-6 sm:py-3.5 border-t border-white/10 bg-white/[0.02] flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2 text-xs text-white/50">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>Official URLs of Madhav Institute of Technology & Science</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-white/10 hover:bg-white/15 text-white text-xs font-medium transition-colors"
          >
            Close
          </button>
        </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );

  return createPortal(modalContent, document.body);
}
