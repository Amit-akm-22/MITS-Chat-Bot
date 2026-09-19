import React from 'react';
import { motion } from 'framer-motion';
import { ArrowLeft, Github, Linkedin, Mail, ExternalLink, Code } from 'lucide-react';
import { Link } from 'react-router-dom';

export default function DeveloperPage() {
  return (
    <div className="min-h-screen bg-[#0A0A0B] text-white relative overflow-hidden font-sans">
      {/* Ambient Background */}
      <div className="absolute inset-0 w-full h-full overflow-hidden pointer-events-none">
        <div className="absolute top-0 left-1/4 w-[500px] h-[500px] bg-blue-600/[0.05] rounded-full mix-blend-normal filter blur-[120px] animate-pulse" />
        <div className="absolute bottom-1/4 right-1/4 w-[400px] h-[400px] bg-indigo-500/[0.05] rounded-full mix-blend-normal filter blur-[100px] animate-pulse delay-700" />
      </div>

      {/* Navigation */}
      <nav className="relative z-20 w-full p-6">
        <Link 
          to="/" 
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
            className="w-28 h-28 rounded-full mb-6 bg-gradient-to-br from-blue-500 to-indigo-600 p-[3px] shadow-2xl shadow-blue-500/20"
          >
            <div className="w-full h-full rounded-full bg-[#0A0A0B] flex items-center justify-center overflow-hidden">
              <span className="text-3xl font-bold text-transparent bg-clip-text bg-gradient-to-r from-blue-400 to-indigo-400">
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
            <a href="https://ayanahmedkhan.vercel.app/" target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.1] transition-colors">
              <ExternalLink className="w-5 h-5 text-white/70" />
              <span className="text-sm font-medium">Portfolio</span>
            </a>
            <a href="https://github.com/AyanAhmedKhan" target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.1] transition-colors">
              <Github className="w-5 h-5 text-white/70" />
              <span className="text-sm font-medium">GitHub</span>
            </a>
            <a href="https://www.linkedin.com/in/ayan-ahmed-khan-95978620a/" target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.1] transition-colors">
              <Linkedin className="w-5 h-5 text-white/70" />
              <span className="text-sm font-medium">LinkedIn</span>
            </a>
            <a href="mailto:ayan.ahmedkhan591@gmail.com" className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-white/[0.05] hover:bg-white/[0.1] border border-white/[0.1] transition-colors">
              <Mail className="w-5 h-5 text-white/70" />
              <span className="text-sm font-medium">Contact</span>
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
          <div className="backdrop-blur-md bg-white/[0.02] border border-white/[0.05] rounded-3xl p-8 hover:bg-white/[0.04] transition-colors">
            <div className="w-12 h-12 rounded-2xl bg-blue-500/10 flex items-center justify-center mb-6">
              <Code className="w-6 h-6 text-blue-400" />
            </div>
            <h3 className="text-xl font-bold mb-3">MITS AI Copilot</h3>
            <p className="text-white/50 text-sm leading-relaxed mb-6">
              An advanced Retrieval-Augmented Generation (RAG) system built with FastAPI, PostgreSQL pgvector, and React. It serves as an intelligent virtual assistant for Madhav Institute of Technology & Science, capable of answering queries with verified institutional knowledge.
            </p>
            <div className="flex flex-wrap gap-2">
              <span className="px-3 py-1 rounded-full text-xs font-medium bg-white/[0.05] text-white/60">React</span>
              <span className="px-3 py-1 rounded-full text-xs font-medium bg-white/[0.05] text-white/60">FastAPI</span>
              <span className="px-3 py-1 rounded-full text-xs font-medium bg-white/[0.05] text-white/60">PostgreSQL</span>
              <span className="px-3 py-1 rounded-full text-xs font-medium bg-white/[0.05] text-white/60">LangGraph</span>
            </div>
          </div>
          
          {/* About Card */}
          <div className="backdrop-blur-md bg-white/[0.02] border border-white/[0.05] rounded-3xl p-8 hover:bg-white/[0.04] transition-colors">
            <h3 className="text-xl font-bold mb-4 border-b border-white/[0.05] pb-4">About the Developer</h3>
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
        </motion.div>
      </div>
    </div>
  );
}
