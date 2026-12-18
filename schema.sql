create extension if not exists vector;
create table if not exists docs(id text,v int,chunk int,scope text,tenant text,body text,kind text,embedding vector(384), primary key(id,v,chunk));
create table if not exists facts(owner text,k text,v int,val text, primary key(owner,k));
create table if not exists embeddings(owner text,k text,v int,embedding vector(384),primary key(owner,k,v));
create table if not exists requests(id text primary key,owner text,sid text,k text,question text,status text,answer text,trace jsonb,config text,started timestamptz default now(), unique(owner,k));
create table if not exists proposals(id text primary key,owner text,sid text,body jsonb,valid boolean default true);
create table if not exists tickets(space text,id text,owner text,proposal text unique,body jsonb,primary key(space,id));
create table if not exists confirmations(owner text,k text,proposal text,primary key(owner,k));
alter table requests add column if not exists historic boolean default true;
