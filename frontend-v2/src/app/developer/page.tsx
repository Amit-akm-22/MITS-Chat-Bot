"use client";

import React from 'react';
import { motion } from 'framer-motion';
import { ArrowLeft, Mail, ExternalLink, Code } from 'lucide-react';

const GithubIcon = ({ className }: { className?: string }) => (
  <svg
    xmlns="http://www.w3.org/2000/svg"
    width="24"
    height="24"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    className={className}
  >
    <path d="M15 22v-4a4.8 4.8 0 0 0-1-3.5c3 0 6-2 6-5.5.08-1.25-.27-2.48-1-3.5.28-1.15.28-2.35 0-3.5 0 0-1 0-3 1.5-2.64-.5-5.36-.5-8 0C6 2 5 2 5 2c-.3 1.15-.3 2.35 0 3.5A5.403 5.403 0 0 0 4 9c0 3.5 3 5.5 6 5.5-.39.49-.68 1.05-.85 1.65-.17.6-.22 1.23-.15 1.85v4" />
    <path d="M9 18c-4.51 2-5-2-7-2" />
  </svg>
);

const LinkedinIcon = ({ className }: { className?: string }) => (
  <svg
    xmlns="http://www.w3.org/2000/svg"
    width="24"
    height="24"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    className={className}
  >
    <path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4v-7a6 6 0 0 1 6-6z" />
    <rect width="4" height="12" x="2" y="9" />
    <circle cx="4" cy="4" r="2" />
  </svg>
);
import Link from 'next/link';

export default function DeveloperPage() {
  return (
    <div className="min-h-screen bg-[#0A0A0B] text-white relative overflow-hidden font-sans">
      {/* Ambient Background */}
      <div className="absolute inset-0 w-full h-full overflow-hidden pointer-events-none">
        <div className="absolute top-0 left-1/4 w-[500px] h-[500px] bg-violet-600/[0.05] rounded-full mix-blend-normal filter blur-[120px] animate-pulse" />
        <div className="absolute bottom-1/4 right-1/4 w-[400px] h-[400px] bg-indigo-500/[0.05] rounded-full mix-blend-normal filter blur-[100px] animate-pulse delay-700" />
      </div>

      {/* Navigation */}
      <nav className="relative z-20 w-full p-6">
        <Link 
          href="/" 
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] border border-white/[0.06] hover:border-white/[0.12] transition-all text-sm font-medium text-white/70 hover:text-white"
        >
          <ArrowLeft className="w-4 h-4" />
          Back to Chat
        </Link>
      </nav>

      {/* Content */}
      <div className="relative z-10 max-w-4xl mx-auto px-6 pt-12 pb-24">
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6 }}
          className="flex flex-col items-center text-center mb-16"
        >
          <motion.div 
            initial={{ scale: 0.8, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ delay: 0.2, type: "spring", stiffness: 200 }}
            className="w-28 h-28 rounded-full mb-6 bg-gradient-to-br from-violet-500 to-indigo-600 p-[3px] shadow-2xl shadow-violet-500/20"
          >
            <div className="w-full h-full rounded-full bg-[#0A0A0B] flex items-center justify-center overflow-hidden">
              <span className="text-3xl font-bold text-transparent bg-clip-text bg-gradient-to-r from-violet-400 to-indigo-400">
                AK
              </span>
            </div>
          </motion.div>

          <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight mb-4 text-white">
            Ayan Ahmed Khan
          </h1>
          <p className="text-lg text-white/50 max-w-2xl mb-8">
            Full-Stack Developer & AI Enthusiast. Creator of the MITS AI Copilot, focused on building intelligent systems that enhance educational accessibility.
          </p>

          <div className="flex flex-wrap justify-center gap-4">
            <a href="https://ayanahmedkhan.vercel.app/" target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.1] transition-colors group">
              <ExternalLink className="w-5 h-5 text-white/70 group-hover:text-violet-400 transition-colors" />
              <span className="text-sm font-medium group-hover:text-white transition-colors">Portfolio</span>
            </a>
            <a href="https://github.com/AyanAhmedKhan" target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.1] transition-colors group">
              <GithubIcon className="w-5 h-5 text-white/70 group-hover:text-violet-400 transition-colors" />
              <span className="text-sm font-medium group-hover:text-white transition-colors">GitHub</span>
            </a>
            <a href="https://www.linkedin.com/in/ayan-ahmed-khan-95978620a/" target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.1] transition-colors group">
              <LinkedinIcon className="w-5 h-5 text-white/70 group-hover:text-violet-400 transition-colors" />
              <span className="text-sm font-medium group-hover:text-white transition-colors">LinkedIn</span>
            </a>
            <a href="mailto:ayan.ahmedkhan591@gmail.com" className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.1] transition-colors group">
              <Mail className="w-5 h-5 text-white/70 group-hover:text-violet-400 transition-colors" />
              <span className="text-sm font-medium group-hover:text-white transition-colors">Contact</span>
            </a>
          </div>
        </motion.div>

        <motion.div 
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, delay: 0.3 }}
          className="grid grid-cols-1 md:grid-cols-2 gap-6"
        >
          {/* Project Card */}
          <div className="backdrop-blur-md bg-white/[0.02] border border-white/[0.05] rounded-3xl p-8 hover:bg-white/[0.04] transition-colors relative group overflow-hidden">
            <div className="absolute inset-0 bg-gradient-to-br from-violet-500/10 to-indigo-500/10 opacity-0 group-hover:opacity-100 transition-opacity duration-500" />
            <div className="relative z-10">
              <div className="w-12 h-12 rounded-2xl bg-violet-500/10 flex items-center justify-center mb-6">
                <Code className="w-6 h-6 text-violet-400" />
              </div>
              <h3 className="text-xl font-bold mb-3 text-white">MITS AI Copilot</h3>
              <p className="text-white/50 text-sm leading-relaxed mb-6">
                An advanced Retrieval-Augmented Generation (RAG) system built with FastAPI, PostgreSQL pgvector, and Next.js. It serves as an intelligent virtual assistant for Madhav Institute of Technology & Science, capable of answering queries with verified institutional knowledge.
              </p>
              <div className="flex flex-wrap gap-2">
                <span className="px-3 py-1 rounded-full text-xs font-medium bg-white/[0.05] text-white/60">Next.js 15</span>
                <span className="px-3 py-1 rounded-full text-xs font-medium bg-white/[0.05] text-white/60">FastAPI</span>
                <span className="px-3 py-1 rounded-full text-xs font-medium bg-white/[0.05] text-white/60">PostgreSQL</span>
                <span className="px-3 py-1 rounded-full text-xs font-medium bg-white/[0.05] text-white/60">LangGraph</span>
              </div>
            </div>
          </div>
          
          {/* About Card */}
          <div className="backdrop-blur-md bg-white/[0.02] border border-white/[0.05] rounded-3xl p-8 hover:bg-white/[0.04] transition-colors relative group overflow-hidden">
             <div className="absolute inset-0 bg-gradient-to-br from-indigo-500/10 to-violet-500/10 opacity-0 group-hover:opacity-100 transition-opacity duration-500" />
             <div className="relative z-10">
                <h3 className="text-xl font-bold mb-4 border-b border-white/[0.05] pb-4 text-white">About the Developer</h3>
                <div className="space-y-4 text-sm text-white/50 leading-relaxed">
                  <p>
                    As a student and developer at MITS Gwalior, I noticed a gap in how quickly students and parents could access accurate institutional information.
                  </p>
                  <p>
                    The MITS AI Copilot was developed to bridge this gap, leveraging modern LLMs and vector search to provide instant, accurate, and 24/7 assistance.
                  </p>
                  <p>
                    My passion lies in creating seamless software architectures and building products that solve real-world problems.
                  </p>
                </div>
            </div>
          </div>
        </motion.div>
      </div>
    </div>
  );
}
